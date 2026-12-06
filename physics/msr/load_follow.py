# physics/msr/load_follow.py — MSR load following: heat-removal-driven & self-regulating.
# Where a PWR load-follows by COMMANDING power (rods + boron drive the core), an MSR
# load-follows the other way round: the LOAD is the driver and the reactor is the follower.
# Heat removal at the secondary side (MSRE: radiator air-flow doors) sets demand, and the
# prompt negative fuel-salt coefficient [M-5] pulls core power to match with little or no
# rod motion. No new feedback physics is introduced here (INV-M9) — this module is a
# reparametrization of the [M-7] criticality balance and the [M-8b] steady graphite balance.
# Timescale: MESO (day view, hours-resolved) + YEARLY (aggregation only) — MSRSpec.md §4 note.
# Spec ref: MSRSpec.md [M-22a]..[M-22j].

from __future__ import annotations

from typing import Any, Callable

import numpy as np
from scipy.integrate import solve_ivp

from config import (
    ALPHA_FUEL_MSR,
    ALPHA_GRAPH_MSR,
    CP_SALT_MSR,
    EPS_STRIP_MSR,
    GAMMA_GRAPH_HEAT_MSR,
    LF_CLOCK_LOW_START_H,
    LF_CLOCK_PEAK_START_H,
    LF_CLOCK_RAMP_DOWN_START_H,
    LF_CLOCK_RAMP_UP_START_H,
    LF_DAY_CYCLE_PTS,
    LF_DAY_HOURS,
    LF_MANOEUVRE_DAYS_PER_WEEK,
    LF_SETTLE_DAYS,
    MDOT_SALT_MSR,
    MSR_CONTROL_CONSTANT_T_OUT,
    MSR_CONTROL_MODE_DEFAULT,
    ODE_ATOL,
    ODE_METHOD,
    ODE_RTOL,
    P_RATED_MSR_TH,
    R_FG_MSR,
    RATED_FLUX,
    T_FUEL_REF_MSR,
    T_LIQUIDUS_MSR,
    T_OUT_MSR,
    TAU_STRIP_MSR,
)
from physics.msr.xenon import (
    iodine_equilibrium,
    xenon_equilibrium,
    xenon_iodine_offgas,
    xenon_reactivity,
)

# Combined isothermal coefficient (fuel + graphite move together at steady state) [M-22d].
_ALPHA_SUM: float = ALPHA_FUEL_MSR + ALPHA_GRAPH_MSR


# ── Steady-state structure: the algebra behind [M-22d] ────────────────────────

def graphite_offset_C(n: float) -> float:
    """
    Steady-state graphite-above-salt temperature offset at power fraction n. [M-22c]

    Setting dT_graph/dt = 0 in [M-8b] gives T_graph − T_fuel = R_fg·γ_g·P₀·n: a fraction
    γ_g of fission power is deposited directly in the graphite by gamma heating and can
    only leave through the fuel↔graphite resistance, so the graphite necessarily sits
    ABOVE the salt (≈ +7.2 °C at rated power). This is intended physics, not a bug.

    Args:
        n: thermal power fraction [dimensionless]
    Returns:
        ΔT_fg = T_graph − T_fuel [degC]
    """
    return R_FG_MSR * GAMMA_GRAPH_HEAT_MSR * P_RATED_MSR_TH * float(n)


def core_delta_t_C(n: float, f_flow: float = 1.0) -> float:
    """
    Core temperature rise across the salt at power fraction n. [M-22e]

    ΔT_core = n·P₀ / (ṁ_f(f_flow)·Cp_f). Reproduces the MSRE anchor A3 (≈28 °C) at
    n = f_flow = 1 from the config mass flow — it is not a stored constant.

    Args:
        n:      thermal power fraction [dimensionless]
        f_flow: pump / salt-flow fraction [dimensionless]
    Returns:
        ΔT_core = T_out − T_in [degC]
    """
    mdot = MDOT_SALT_MSR * max(float(f_flow), 1e-6)
    return float(n) * P_RATED_MSR_TH / (mdot * CP_SALT_MSR)


def core_temperatures_C(T_fuel_C: float, n: float, f_flow: float = 1.0) -> tuple[float, float]:
    """
    Split the core-average salt temperature into outlet and inlet legs. [M-22e]

    T_out = T_fuel + ΔT_core/2 ;  T_in = T_fuel − ΔT_core/2. T_fuel is the core AVERAGE
    (config anchors T_FUEL_REF_MSR ≈ (T_IN_MSR + T_OUT_MSR)/2), so the legs fan out
    symmetrically about it as power rises.

    Args:
        T_fuel_C: core-average fuel-salt temperature [degC]
        n:        thermal power fraction [dimensionless]
        f_flow:   pump / salt-flow fraction [dimensionless]
    Returns:
        (T_out, T_in) [degC]
    """
    half = 0.5 * core_delta_t_C(n, f_flow)
    return float(T_fuel_C) + half, float(T_fuel_C) - half


def freeze_margin_C(T_in_C: float, T_liquidus_C: float = T_LIQUIDUS_MSR) -> float:
    """
    Margin from the coldest primary-loop salt to the freeze limit. [M-22f]

    M_freeze = T_in − T_liquidus, and must stay > 0. The cold leg (core inlet) is the
    coldest salt in the primary loop, so it sets the margin. Liquidus (450 °C), not
    solidus (434 °C), is the limit: solids begin precipitating at the liquidus.

    Args:
        T_in_C:       core-inlet (cold-leg) salt temperature [degC]
        T_liquidus_C: fuel-salt liquidus temperature [degC]
    Returns:
        freeze margin [degC]; negative means the salt is freezing
    """
    return float(T_in_C) - float(T_liquidus_C)


# ── The two documented control modes: [M-22g] / [M-22h] ──────────────────────

def self_regulating_fuel_temp_C(n: float, delta_rho_xe: float = 0.0) -> float:
    """
    Core-average salt temperature with the rods parked (ρ_ext ≡ 0). [M-22g]

    Solving the [M-22d] criticality balance for T_fuel:
        T_fuel = T_fuel,rated − [α_g·(ΔT_fg(n) − ΔT_fg(1)) + δρ_Xe] / (α_f + α_g)

    THIS is MSR self-regulation: criticality PINS the temperature, so the core will sit
    wherever the balance is satisfied and accept whatever power the load asks for. The
    only drift is the small power-defect term (≈1.5 °C over 100 %→25 %) plus whatever
    the xenon swing forces (which is why off-gas stripping matters — see [M-22g] note).

    Args:
        n:            thermal power fraction [dimensionless]
        delta_rho_xe: xenon reactivity relative to the rated point [dk/k]
    Returns:
        T_fuel core-average [degC]
    """
    drift = ALPHA_GRAPH_MSR * (graphite_offset_C(n) - graphite_offset_C(1.0)) + float(delta_rho_xe)
    return T_FUEL_REF_MSR - drift / _ALPHA_SUM


def constant_outlet_fuel_temp_C(n: float, f_flow: float = 1.0) -> float:
    """
    Core-average salt temperature when rods pin the outlet leg (MSRE scheme). [M-22h]

    T_out ≡ T_out,rated ⇒ T_fuel = T_out,rated − ΔT_core(n, f_flow)/2. As power falls the
    core ΔT collapses, so holding the outlet fixed drags the core AVERAGE up — which the
    rods must then pay for (see rod_trim_pcm).

    Args:
        n:      thermal power fraction [dimensionless]
        f_flow: pump / salt-flow fraction [dimensionless]
    Returns:
        T_fuel core-average [degC]
    """
    return T_OUT_MSR - 0.5 * core_delta_t_C(n, f_flow)


def rod_trim_pcm(T_fuel_C: float, n: float, delta_rho_xe: float = 0.0) -> float:
    """
    External reactivity operators must insert to hold a given T_fuel at power n. [M-22h]

    ρ_ext = −[(α_f+α_g)·(T_fuel − T_fuel,rated) + α_g·(ΔT_fg(n) − ΔT_fg(1)) + δρ_Xe]

    Zero by construction in SELF_REGULATING mode (that mode solves the same balance for
    T_fuel instead). In CONSTANT_T_OUT mode this is the MSRE's "very limited correction in
    rod position" (anchor A14: |ρ_ext| < 150 pcm over 25–100 % power) — contrast the PWR,
    which needs soluble boron plus rods for the same manoeuvre.

    Args:
        T_fuel_C:     core-average fuel-salt temperature being held [degC]
        n:            thermal power fraction [dimensionless]
        delta_rho_xe: xenon reactivity relative to the rated point [dk/k]
    Returns:
        ρ_ext [pcm]; positive = withdraw rods (add reactivity)
    """
    rho = (
        _ALPHA_SUM * (float(T_fuel_C) - T_FUEL_REF_MSR)
        + ALPHA_GRAPH_MSR * (graphite_offset_C(n) - graphite_offset_C(1.0))
        + float(delta_rho_xe)
    )
    return -rho * 1e5


def operating_point(
    n: float,
    f_flow: float = 1.0,
    delta_rho_xe: float = 0.0,
    control_mode: str = MSR_CONTROL_MODE_DEFAULT,
) -> dict[str, float]:
    """
    Full steady load-following operating point at demand n. [M-22d]..[M-22h]

    Dispatches to the requested control mode and returns every derived temperature and
    the rod trim. At n = 1, f_flow = 1, δρ_Xe = 0 BOTH modes return the MSRE rated point
    (T_fuel = 649, T_out = 663, T_in = 635, ρ_ext = 0) — anchor A12 / invariant INV-M9.

    Args:
        n:            thermal power fraction (= grid demand D) [dimensionless]
        f_flow:       pump / salt-flow fraction [dimensionless]
        delta_rho_xe: xenon reactivity relative to the rated point [dk/k]
        control_mode: MSR_CONTROL_SELF_REGULATING or MSR_CONTROL_CONSTANT_T_OUT
    Returns:
        dict with T_fuel_C, T_graph_C, T_out_C, T_in_C, freeze_margin_C, rho_ext_pcm,
        delta_T_core_C [all degC except rho_ext_pcm in pcm]
    """
    if control_mode == MSR_CONTROL_CONSTANT_T_OUT:
        T_fuel = constant_outlet_fuel_temp_C(n, f_flow)
    else:
        T_fuel = self_regulating_fuel_temp_C(n, delta_rho_xe)

    T_out, T_in = core_temperatures_C(T_fuel, n, f_flow)
    return {
        "T_fuel_C": T_fuel,
        "T_graph_C": T_fuel + graphite_offset_C(n),
        "T_out_C": T_out,
        "T_in_C": T_in,
        "delta_T_core_C": core_delta_t_C(n, f_flow),
        "freeze_margin_C": freeze_margin_C(T_in),
        "rho_ext_pcm": rod_trim_pcm(T_fuel, n, delta_rho_xe),
    }


# ── Lifetime aggregation: [M-22j] ────────────────────────────────────────────

def daily_average_frac(d_high: float, d_low: float) -> float:
    """
    Energy-average demand over one 12-3-6-3 manoeuvre day. [M-22j]

    Segments (fractions of rated): 12 h at d_high, two 3 h linear ramps between d_high and
    d_low (each averaging (d_high+d_low)/2), and 6 h at d_low ⇒ (5·d_high + 3·d_low)/8.
    Identical to the PWR's lf_daily_average_frac so both reactors face the same grid duty.

    The night low is clamped to the peak: a "low" above the peak is not a manoeuvre, and
    leaving it unclamped would return an average ABOVE the peak power. simulate_load_follow_day
    applies the same clamp, so the aggregation and the day view can never disagree.

    Args:
        d_high: daytime peak demand fraction [0, 1]
        d_low:  night-time low demand fraction [0, 1]; clamped to d_high
    Returns:
        daily energy-average demand fraction [0, 1]
    """
    hi = float(d_high)
    lo = min(float(d_low), hi)
    return (5.0 * hi + 3.0 * lo) / 8.0


def weekly_average_frac(d_high: float, d_low: float, schedule: str) -> float:
    """
    Weekly-average demand under a load-following schedule. [M-22j]

    ``schedule`` manoeuvre days follow the 12-3-6-3 cycle; remaining days run flat at
    d_high. This is the sustained-equivalent power fed to the long-scale run, so burnup
    [M-11], graphite fluence [M-13] and vessel fluence [M-14] all reflect load following.

    Args:
        d_high:   daytime peak demand fraction [0, 1]
        d_low:    night-time low demand fraction [0, 1]; clamped to d_high
        schedule: LF_SCHEDULE_WEEKDAY or LF_SCHEDULE_EVERYDAY
    Returns:
        weekly energy-average demand fraction [0, 1]
    """
    days = int(LF_MANOEUVRE_DAYS_PER_WEEK.get(schedule, 7))
    return (days * daily_average_frac(d_high, d_low) + (7 - days) * float(d_high)) / 7.0


def effective_power_frac(
    power_frac: float,
    low_frac: float,
    schedule: str,
    load_following: bool,
) -> float:
    """
    Sustained-equivalent power fraction driving the life projection. [M-22j]

    The weekly average when load following is on, else the flat commanded power. Single
    source used by both the sidebar read-out and the lifetime long-scale re-run so they
    cannot drift apart.

    Args:
        power_frac:     commanded / daytime-peak power fraction [0, 1]
        low_frac:       night-time low power fraction [0, 1]
        schedule:       LF_SCHEDULE_WEEKDAY or LF_SCHEDULE_EVERYDAY
        load_following: whether the manoeuvre is active
    Returns:
        sustained-equivalent power fraction [0, 1]
    """
    if not load_following:
        return float(power_frac)
    return weekly_average_frac(float(power_frac), float(low_frac), schedule)


# ── The settled 24 h day: [M-22a],[M-22b] + off-gas xenon [M-9] ──────────────

def demand_profile(d_high: float, d_low: float) -> Callable[[float], float]:
    """
    Clock-anchored 12-3-6-3 grid-demand profile D(t). [M-22a]

    Periodic with a 24 h period (t = seconds from midnight, wrapped):
        00:00-05:00  night low        05:00-08:00  morning ramp up
        08:00-20:00  daytime peak     20:00-23:00  evening ramp down
        23:00-24:00  night low
    In an MSR this profile is the SECONDARY heat-removal command (radiator doors / feedwater
    flow), not a rod-driven power setpoint — the reactor follows it via [M-22b].

    Args:
        d_high: daytime peak demand fraction [0, 1]
        d_low:  night-time low demand fraction [0, 1]
    Returns:
        D(t) callable, t in seconds
    """
    up0 = float(LF_CLOCK_RAMP_UP_START_H)
    pk0 = float(LF_CLOCK_PEAK_START_H)
    dn0 = float(LF_CLOCK_RAMP_DOWN_START_H)
    lo0 = float(LF_CLOCK_LOW_START_H)

    def _demand(t: float) -> float:
        h = (t / 3600.0) % 24.0
        if h < up0:
            return d_low
        if h < pk0:
            return d_low + (d_high - d_low) * (h - up0) / (pk0 - up0)
        if h < dn0:
            return d_high
        if h < lo0:
            return d_high + (d_low - d_high) * (h - dn0) / (lo0 - dn0)
        return d_low

    return _demand


def _integrate_offgas_xenon(
    demand: Callable[[float], float],
    d_high: float,
    eps_strip: float,
    t_end_s: float,
    t_eval: np.ndarray,
) -> Any:
    """
    Integrate the off-gas I/Xe chain at the prescribed load-follow flux. [M-9a],[M-9b]

    φ(t) = D(t)·φ_rated. Starts from the daytime-peak equilibrium so a few repeating days
    settle the daily oscillation. Radau per INV-M7; raises on solver failure (no silent
    failures).

    Args:
        demand:    D(t) callable [dimensionless], t in seconds
        d_high:    daytime peak demand fraction (sets the initial equilibrium) [0, 1]
        eps_strip: off-gas strip efficiency [dimensionless, 0..1]
        t_end_s:   integration horizon [s]
        t_eval:    output times [s]
    Returns:
        scipy OdeResult with y = [I, Xe]
    """
    phi_high = RATED_FLUX * float(d_high)
    y0 = [
        iodine_equilibrium(phi_high),
        xenon_equilibrium(phi_high, eps_strip=eps_strip, tau_strip=TAU_STRIP_MSR),
    ]

    def _rhs(t: float, y: np.ndarray) -> list[float]:
        phi = RATED_FLUX * float(demand(t))
        dI, dXe = xenon_iodine_offgas(
            float(y[0]), float(y[1]), phi, eps_strip=eps_strip, tau_strip=TAU_STRIP_MSR,
        )
        return [dI, dXe]

    sol = solve_ivp(
        _rhs, (0.0, t_end_s), y0,
        method=ODE_METHOD, rtol=ODE_RTOL, atol=ODE_ATOL, t_eval=t_eval,
    )
    if not sol.success:
        raise RuntimeError(f"MSR load-follow xenon ODE failed: {sol.message}")
    return sol


def simulate_load_follow_day(
    d_high: float,
    d_low: float,
    f_flow: float = 1.0,
    eps_strip: float = EPS_STRIP_MSR,
    control_mode: str = MSR_CONTROL_MODE_DEFAULT,
) -> dict[str, Any]:
    """
    Build the settled 24 h clock-anchored MSR load-following day. [M-22]

    The load is the driver: the 12-3-6-3 demand profile [M-22a] sets secondary heat
    removal, power follows it [M-22b], and underneath:

      • Off-gas Xe-135 from the full [M-9] chain at φ(t) = D(t)·φ_rated, integrated over
        LF_SETTLE_DAYS repeating days so the reported day is the periodic oscillation.
      • Core temperatures from the [M-22d] criticality balance in the selected control
        mode — quasi-static because the thermal time constant (~s) is negligible against
        the manoeuvre (~h), which is exactly what [M-22b] asserts.
      • Rod trim [M-22h] — identically zero when SELF_REGULATING.

    Args:
        d_high:       daytime peak demand [fraction of rated, 0..1]
        d_low:        night-time low demand [fraction of rated, 0..1]
        f_flow:       pump / salt-flow fraction [dimensionless]
        eps_strip:    off-gas strip efficiency [dimensionless, 0..1]
        control_mode: MSR_CONTROL_SELF_REGULATING or MSR_CONTROL_CONSTANT_T_OUT
    Returns:
        dict of numpy arrays over the settled day (t_h clock hours 0-24, power_pct,
        rho_xe_pcm, rho_ext_pcm, T_fuel_C, T_graph_C, T_out_C, T_in_C, freeze_margin_C)
        plus the scalar KPIs from day_kpis() and the inputs.
    """
    d_hi = float(np.clip(d_high, 0.05, 1.0))
    d_lo = float(np.clip(d_low, 0.05, d_hi))
    flow = max(float(f_flow), 0.05)
    demand = demand_profile(d_hi, d_lo)

    n_days = max(1, int(LF_SETTLE_DAYS))
    pts_per_day = int(LF_DAY_CYCLE_PTS) - 1
    t_end = n_days * float(LF_DAY_HOURS) * 3600.0
    t_eval = np.linspace(0.0, t_end, n_days * pts_per_day + 1)

    sol = _integrate_offgas_xenon(demand, d_hi, eps_strip, t_end, t_eval)

    # Keep only the last (settled, periodic) day, remapped to clock hours 0-24.
    sl = slice((n_days - 1) * pts_per_day, None)
    t_s = np.asarray(sol.t[sl], dtype=float)
    t_clock_h = (t_s - t_s[0]) / 3600.0
    n_arr = np.array([demand(float(t)) for t in t_s], dtype=float)
    Xe = np.asarray(sol.y[1][sl], dtype=float)

    # Xenon referenced to the rated point, so the balance reads zero at full power.
    rho_xe_dk = np.array([xenon_reactivity(float(x)) for x in Xe], dtype=float)
    rho_xe_rated = xenon_reactivity(
        xenon_equilibrium(RATED_FLUX, eps_strip=eps_strip, tau_strip=TAU_STRIP_MSR)
    )
    d_rho_xe = rho_xe_dk - rho_xe_rated

    pts = [
        operating_point(float(n), flow, float(dxe), control_mode)
        for n, dxe in zip(n_arr, d_rho_xe)
    ]

    sim: dict[str, Any] = {
        "t_h": t_clock_h,
        "power_pct": n_arr * 100.0,
        "rho_xe_pcm": rho_xe_dk * 1e5,
        "d_rho_xe_pcm": d_rho_xe * 1e5,
        "rho_ext_pcm": np.array([p["rho_ext_pcm"] for p in pts]),
        "T_fuel_C": np.array([p["T_fuel_C"] for p in pts]),
        "T_graph_C": np.array([p["T_graph_C"] for p in pts]),
        "T_out_C": np.array([p["T_out_C"] for p in pts]),
        "T_in_C": np.array([p["T_in_C"] for p in pts]),
        "freeze_margin_C": np.array([p["freeze_margin_C"] for p in pts]),
        "d_high_pct": d_hi * 100.0,
        "d_low_pct": d_lo * 100.0,
        "eps_strip": float(eps_strip),
        "control_mode": control_mode,
    }
    sim.update(day_kpis(sim))
    return sim


def day_kpis(sim: dict[str, Any]) -> dict[str, float]:
    """
    Scalar KPIs for one settled MSR load-following day. [M-22]

    Energy terms integrate the dispatched demand; the swing terms are what the load-
    following view exists to show (xenon see-saw, self-regulating temperature drift, rod
    trim range, worst freeze margin).

    Args:
        sim: partially-built dict from simulate_load_follow_day (arrays only)
    Returns:
        dict of scalar KPIs
    """
    t_h = np.asarray(sim["t_h"], dtype=float)
    n = np.asarray(sim["power_pct"], dtype=float) / 100.0
    hours = float(t_h[-1] - t_h[0])
    p_rated_mw_th = P_RATED_MSR_TH / 1e6

    energy_frac_h = float(np.trapezoid(n, t_h))            # ∫ D dt [fraction·h]
    daily_energy_mwh_th = energy_frac_h * p_rated_mw_th
    baseload_energy_mwh_th = hours * p_rated_mw_th

    rho_xe = np.asarray(sim["rho_xe_pcm"], dtype=float)
    rho_ext = np.asarray(sim["rho_ext_pcm"], dtype=float)
    T_fuel = np.asarray(sim["T_fuel_C"], dtype=float)
    margin = np.asarray(sim["freeze_margin_C"], dtype=float)

    return {
        "daily_avg_pct": (energy_frac_h / hours if hours > 0 else float(np.mean(n))) * 100.0,
        "daily_energy_mwh_th": daily_energy_mwh_th,
        "baseload_energy_mwh_th": baseload_energy_mwh_th,
        "energy_vs_baseload_pct": 100.0 * daily_energy_mwh_th / max(baseload_energy_mwh_th, 1e-9),
        "foregone_mwh_th": baseload_energy_mwh_th - daily_energy_mwh_th,
        "min_power_pct": float(np.min(n) * 100.0),
        "xe_swing_pcm": float(np.max(rho_xe) - np.min(rho_xe)),
        "rho_ext_range_pcm": float(np.max(rho_ext) - np.min(rho_ext)),
        "rho_ext_max_abs_pcm": float(np.max(np.abs(rho_ext))),
        "T_fuel_swing_C": float(np.max(T_fuel) - np.min(T_fuel)),
        "T_fuel_max_C": float(np.max(T_fuel)),
        "min_freeze_margin_C": float(np.min(margin)),
    }
