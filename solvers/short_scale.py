# solvers/short_scale.py — MICRO and MESO timescale integrator (seconds to hours).
# Assembles the full PWR state vector (length 13) and integrates the complete ODE
# system from models/: 6-group kinetics, 2-node thermal, full Xe/I and Sm/Pm Bateman.
# Entry point: run_pwr_short(t_span, y0, ...) ; build_steady_state(...) for critical init.
# All solve_ivp calls: method='Radau', rtol=1e-6, atol=1e-9 (Assumption A2).
# Raises RuntimeError if sol.success is False.

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import brentq

from config import (
    ALPHA_VOID,
    B_REF,
    BETA_TOTAL,
    CP_COOLANT,
    IDX_C,
    IDX_I,
    IDX_N,
    IDX_PM,
    IDX_SM,
    IDX_TCOOL,
    IDX_TFUEL,
    IDX_XE,
    K_I_LOAD_FOLLOW,
    K_P_LOAD_FOLLOW,
    LATENT_HEAT_KJ_KG,
    MDOT_RATED,
    ODE_ATOL,
    ODE_METHOD,
    ODE_RTOL,
    P_RATED_TH,
    PWR_STATE_LEN,
    RATED_FLUX,
    RHO_EXCESS_BOC_PCM,
    SAT_TEMP_PRIMARY_C,
)
from models.pwr import kinetics, samarium, thermal, xenon
from models.pwr.rods import rod_worth_dk_k

# Self-consistently calibrate _RHO_EXCESS_DK_K so rho_net = 0 at the BOC/HFP reference:
# full power, all rods out, equilibrium Xe/Sm, B = B_REF (1200 ppm).
# Phase D.2: unified single excess calibration (+16,496.94 pcm) shared identically by
# operating snapshots (force_critical=False) and all five HFP scenarios (force_critical=True).
_T_f_ref, _T_c_ref = thermal.steady_state_temps(P_RATED_TH, MDOT_RATED)
_rho_static_ref = kinetics.total_reactivity(
    0.0,
    kinetics.doppler_feedback(_T_f_ref),
    kinetics.moderator_feedback(_T_c_ref, B_ppm=float(B_REF)),
    xenon.xenon_reactivity(xenon.xenon_equilibrium(RATED_FLUX)),
    samarium.samarium_reactivity(samarium.samarium_equilibrium()),
    kinetics.boron_reactivity(float(B_REF)),
)
_RHO_EXCESS_DK_K: float = -_rho_static_ref
RHO_EXCESS_HFP_BOC_PCM: float = float(_RHO_EXCESS_DK_K * 1e5)

RhoExtFunc = Callable[[float], float]


def make_rod_step(t_step_s: float, delta_rho: float) -> RhoExtFunc:
    """
    Build an external-reactivity schedule for a single control-rod step (ROD_STEP event).
    Returns rho_ext(t) = delta_rho for t >= t_step_s, else 0.

    Args:
        t_step_s:  time of the step [s]
        delta_rho: inserted reactivity [dk/k] (e.g. +20 pcm = +20e-5)

    Returns:
        rho_ext(t): callable mapping time [s] -> reactivity [dk/k]
    """
    return lambda t: delta_rho if t >= t_step_s else 0.0


def _pwr_rhs(
    t: float,
    y: np.ndarray,
    rho_ext_func: RhoExtFunc,
    rho_bias: float,
    flow_frac_func: Callable[[float], float],
    boron_func: Callable[[float], float],
    decay_heat_func: Callable[[float], float],
    heatsink_frac_func: Callable[[float], float],
) -> np.ndarray:
    """Right-hand side of the length-13 PWR short-scale ODE system.

    flow_frac_func(t) returns coolant flow as a fraction of MDOT_RATED [dimensionless].
    boron_func(t) returns dissolved boron concentration [ppm].
    decay_heat_func(t) returns fission-product decay-heat power [W]; 0 when off.
    heatsink_frac_func(t) returns secondary heat-removal fraction [dimensionless]; 1.0 normal.
    All four are called at the integrator's current t, enabling time-varying drivers.
    """
    n = y[IDX_N]
    C = y[IDX_C]
    T_fuel = y[IDX_TFUEL]
    T_cool = y[IDX_TCOOL]
    I = y[IDX_I]
    Xe = y[IDX_XE]
    Pm = y[IDX_PM]
    Sm = y[IDX_SM]

    # Evaluate time-varying drivers at the integrator's current t.
    mdot_kg_s: float = MDOT_RATED * flow_frac_func(t)
    B_ppm_t: float = boron_func(t)
    P_decay_W: float = decay_heat_func(t)
    heatsink_frac: float = heatsink_frac_func(t)

    # Power and flux scale linearly with the rated-power fraction n.
    P_W = P_RATED_TH * n
    phi = RATED_FLUX * n

    # Total reactivity (Eq I.1.1c) + physical fuel excess + bias.
    # _RHO_EXCESS_DK_K is always present so ODE and snapshot share one reactivity model.
    # rho_bias=0 for physical transients (force_critical=False); compensates for forced-critical starts.
    rho_D = kinetics.doppler_feedback(T_fuel)
    rho_mod = kinetics.moderator_feedback(T_cool, B_ppm=B_ppm_t)
    rho_xe = xenon.xenon_reactivity(Xe)
    rho_sm = samarium.samarium_reactivity(Sm)
    rho_boron = kinetics.boron_reactivity(B_ppm_t)

    # Void reactivity when bulk coolant exceeds saturation temperature. Eq I.1.3 extension.
    # ALPHA_VOID [dk/k per % void]; equilibrium quality model: x_eq = Cp*(T-T_sat)/h_fg.
    # Zero in single-phase operation; activates automatically at two-phase onset during LOFA.
    if T_cool >= SAT_TEMP_PRIMARY_C:
        _void_pct = min(100.0, CP_COOLANT * (T_cool - SAT_TEMP_PRIMARY_C)
                        / (LATENT_HEAT_KJ_KG * 1000.0) * 100.0)
    else:
        _void_pct = 0.0
    rho_void = ALPHA_VOID * _void_pct  # dk/k

    rho = (
        kinetics.total_reactivity(rho_ext_func(t), rho_D, rho_mod, rho_xe, rho_sm, rho_boron)
        + _RHO_EXCESS_DK_K
        + rho_bias
        + rho_void
    )

    dn, dC = kinetics.six_group_kinetics(n, C, rho)
    dT_fuel, dT_cool = thermal.thermal_node_odes(
        T_fuel, T_cool, P_W, mdot_kg_s,
        decay_heat_W=P_decay_W,
        heatsink_frac=heatsink_frac,
    )
    dI, dXe = xenon.xenon_iodine_bateman(I, Xe, phi)
    dPm, dSm = samarium.promethium_samarium_bateman(Pm, Sm, phi)

    dy = np.empty(PWR_STATE_LEN)
    dy[IDX_N] = dn
    dy[IDX_C] = dC
    dy[IDX_TFUEL] = dT_fuel
    dy[IDX_TCOOL] = dT_cool
    dy[IDX_I] = dI
    dy[IDX_XE] = dXe
    dy[IDX_PM] = dPm
    dy[IDX_SM] = dSm
    return dy


def build_steady_state(
    power_fraction: float,
    B_ppm: float = B_REF,
    mdot_kg_s: float = MDOT_RATED,
    *,
    force_critical: bool = True,
) -> tuple[np.ndarray, float]:
    """
    Build a self-consistent steady state at a given power level.

    Sets every state variable to its equilibrium value (precursors, temperatures, Xe/I, Sm/Pm)
    and returns the reactivity bias for the ODE.

    Args:
        power_fraction:  initial power as a fraction of rated [dimensionless], in (0, 1]
        B_ppm:           soluble boron concentration [ppm]
        mdot_kg_s:       coolant mass flow rate [kg/s]
        force_critical:  if True (default), bias cancels all feedbacks so ODE starts at ρ=0.
                         Backward-compatible default for run_scram / run_ria callers.
                         If False, bias=0 and the ODE starts at the physical net reactivity
                         (snapshot state), enabling physically correct off-critical transients.

    Returns:
        y0:       length-13 initial state vector
        rho_bias: constant reactivity offset [dk/k] added to every ODE step.
                  force_critical=True:  rho_bias = -(rho_static + _RHO_EXCESS_DK_K); ρ_net(t=0) = 0
                                        (0.0 at BOC/HFP B=B_REF=1200 ppm, rods withdrawn)
                  force_critical=False: rho_bias = 0.0;
                                        ρ_net(t=0) = rho_static + _RHO_EXCESS_DK_K (unified calibration)
    """
    n0 = power_fraction
    P0 = P_RATED_TH * n0
    phi0 = RATED_FLUX * n0

    C0 = kinetics.precursor_equilibrium(n0)
    T_fuel0, T_cool0 = thermal.steady_state_temps(P0, mdot_kg_s)
    I0 = xenon.iodine_equilibrium(phi0)
    Xe0 = xenon.xenon_equilibrium(phi0)
    Pm0 = samarium.promethium_equilibrium(phi0)
    # Sm equilibrium is flux-independent for phi>0; at zero power there is no equilibrium.
    Sm0 = samarium.samarium_equilibrium() if phi0 > 0 else 0.0

    y0 = np.empty(PWR_STATE_LEN)
    y0[IDX_N] = n0
    y0[IDX_C] = C0
    y0[IDX_TFUEL] = T_fuel0
    y0[IDX_TCOOL] = T_cool0
    y0[IDX_I] = I0
    y0[IDX_XE] = Xe0
    y0[IDX_PM] = Pm0
    y0[IDX_SM] = Sm0

    rho_static = kinetics.total_reactivity(
        0.0,
        kinetics.doppler_feedback(T_fuel0),
        kinetics.moderator_feedback(T_cool0, B_ppm=B_ppm),
        xenon.xenon_reactivity(Xe0),
        samarium.samarium_reactivity(Sm0),
        kinetics.boron_reactivity(B_ppm),
    )
    if force_critical:
        # Bias cancels rho_static AND _RHO_EXCESS_DK_K so ρ_net(t=0) = 0 exactly.
        # At the BOC/HFP reference (100% power, 100% flow, B=B_REF=1200 ppm, rods out),
        # rho_static + _RHO_EXCESS_DK_K == 0 so rho_bias == 0.0.
        rho_bias = -(rho_static + _RHO_EXCESS_DK_K)
    else:
        # Phase D.2 unified single excess calibration: both physical snapshots and
        # BOC/HFP scenarios use _RHO_EXCESS_DK_K (+16,496.94 pcm) with rho_bias = 0.0.
        rho_bias = 0.0
    return y0, rho_bias


def run_pwr_short(
    t_span: tuple[float, float],
    y0: np.ndarray,
    rho_ext_func: RhoExtFunc | None = None,
    rho_bias: float = 0.0,
    mdot_kg_s: float = MDOT_RATED,
    B_ppm: float = B_REF,
    t_eval: np.ndarray | None = None,
    *,
    flow_frac_func: Callable[[float], float] | None = None,
    boron_func: Callable[[float], float] | None = None,
    decay_heat_func: Callable[[float], float] | None = None,
    heatsink_frac_func: Callable[[float], float] | None = None,
) -> Any:
    """
    Integrate the PWR short-scale (MICRO/MESO) 13-state ODE system with Radau.

    Args:
        t_span:         (t0, tf) integration interval [s]
        y0:             length-13 initial state vector (see build_steady_state)
        rho_ext_func:   external reactivity schedule rho_ext(t) [dk/k]; None -> 0
        rho_bias:       constant criticality bias [dk/k]
        mdot_kg_s:      coolant mass flow rate [kg/s]; used only when flow_frac_func is None
        B_ppm:          soluble boron concentration [ppm]; used only when boron_func is None
        t_eval:         optional times at which to store the solution [s]
        flow_frac_func: optional callable t -> flow fraction of MDOT_RATED [dimensionless].
                        None: wraps mdot_kg_s as a constant (backward-compatible).
        boron_func:     optional callable t -> boron [ppm].
                        None: wraps B_ppm as a constant (backward-compatible).

    Returns:
        sol: scipy OdeResult with dense_output enabled.

    Raises:
        ValueError:   if y0 is not length 13.
        RuntimeError: if the integration fails (sol.success is False).

    Note on max_step: when flow_frac_func or boron_func is non-None (time-varying driver),
    max_step is clamped to 0.05 s so that sharp ramps (e.g. LOFA coastdown tau ~ 10 s)
    are resolved reliably. Constant-driver runs (all None) use max_step=inf (old behaviour).
    """
    if len(y0) != PWR_STATE_LEN:
        raise ValueError(f"y0 must have length {PWR_STATE_LEN}, got {len(y0)}")

    # Detect whether any new dynamic driver was supplied.
    _has_dynamic_driver: bool = (
        (flow_frac_func is not None)
        or (boron_func is not None)
        or (decay_heat_func is not None)
        or (heatsink_frac_func is not None)
    )

    # Build effective callables — constant wrappers preserve byte-for-byte RHS equivalence.
    if rho_ext_func is None:
        rho_ext_func = lambda t: 0.0  # noqa: E731
    if flow_frac_func is None:
        _frac: float = mdot_kg_s / MDOT_RATED
        flow_frac_func = (lambda f: lambda t: f)(_frac)
    if boron_func is None:
        boron_func = (lambda b: lambda t: b)(float(B_ppm))
    if decay_heat_func is None:
        decay_heat_func = lambda t: 0.0  # noqa: E731
    if heatsink_frac_func is None:
        heatsink_frac_func = lambda t: 1.0  # noqa: E731

    # Tighten max_step only when a time-varying driver is present.
    _max_step: float = 0.05 if _has_dynamic_driver else np.inf

    sol = solve_ivp(
        _pwr_rhs,
        t_span,
        y0,
        method=ODE_METHOD,
        rtol=ODE_RTOL,
        atol=ODE_ATOL,
        args=(rho_ext_func, rho_bias, flow_frac_func, boron_func, decay_heat_func, heatsink_frac_func),
        dense_output=True,
        t_eval=t_eval,
        max_step=_max_step,
    )
    if not sol.success:
        raise RuntimeError(
            f"PWR short-scale integration failed at t={sol.t[-1]:.4f}s: {sol.message}"
        )
    return sol


def reactivity_components(
    sol: Any,
    rho_ext_func: RhoExtFunc | None = None,
    rho_bias: float = 0.0,
    B_ppm: float = B_REF,
    *,
    boron_func: Callable[[float], float] | None = None,
) -> dict[str, np.ndarray]:
    """
    Post-process a solved trajectory into per-component reactivity time series [dk/k].

    This is the single source of truth for reactivity diagnostics — the same physics
    path the ODE RHS uses, replayed over the stored trajectory.  Eq I.1.1c components.

    Args:
        sol:          OdeResult from run_pwr_short
        rho_ext_func: the external-reactivity schedule used in the run (None -> 0)
        rho_bias:     the criticality bias used in the run [dk/k]
        B_ppm:        soluble boron concentration used in the run [ppm]; used only
                      when boron_func is None (constant-boron scenarios).
        boron_func:   optional callable t -> boron [ppm] for time-varying scenarios
                      (e.g. boron_dilution).  When supplied, boron and moderator are
                      recomputed at every trajectory point using the actual boron
                      history, so comps["total"] exactly matches the ODE net reactivity.

    Returns:
        dict of arrays keyed 'external', 'doppler', 'moderator', 'xenon', 'samarium',
        'boron', 'void', 'excess', 'bias', 'total' — each aligned with sol.t [dk/k].
        'void' is non-zero only when T_cool >= SAT_TEMP_PRIMARY_C (two-phase onset).
        'bias' contains the combined (excess + rho_bias) term so the waterfall display
        shows the net supplementary reactivity; 'excess' holds the raw _RHO_EXCESS_DK_K
        constant for diagnostics. total = sum of all keys except 'excess'.
    """
    if rho_ext_func is None:
        rho_ext_func = lambda t: 0.0  # noqa: E731

    T_fuel = sol.y[IDX_TFUEL]
    T_cool = sol.y[IDX_TCOOL]
    Xe = sol.y[IDX_XE]
    Sm = sol.y[IDX_SM]

    ext = np.array([rho_ext_func(t) for t in sol.t])
    doppler = kinetics.doppler_feedback(T_fuel)
    xe = xenon.xenon_reactivity(Xe)
    sm = samarium.samarium_reactivity(Sm)

    if boron_func is not None:
        # Time-varying boron: compute moderator and boron element-wise so the
        # diagnostic exactly mirrors the ODE which calls boron_func(t) at each step.
        # alpha_mod_pcm_C uses Python max() so B_ppm must be scalar — no vectorisation.
        B_arr = np.array([float(boron_func(t)) for t in sol.t])
        moderator = np.array([
            kinetics.moderator_feedback(float(tc), B_ppm=float(b))
            for tc, b in zip(T_cool, B_arr)
        ])
        boron = np.array([kinetics.boron_reactivity(float(b)) for b in B_arr])
    else:
        moderator = kinetics.moderator_feedback(T_cool, B_ppm=float(B_ppm))
        boron = np.full_like(sol.t, kinetics.boron_reactivity(float(B_ppm)))

    # Void reactivity — mirrors _pwr_rhs exactly; non-zero only when T_cool >= T_sat.
    void_pct = np.where(
        T_cool >= SAT_TEMP_PRIMARY_C,
        np.minimum(
            100.0,
            CP_COOLANT * (T_cool - SAT_TEMP_PRIMARY_C) / (LATENT_HEAT_KJ_KG * 1000.0) * 100.0,
        ),
        0.0,
    )
    void_arr = ALPHA_VOID * void_pct  # dk/k

    # bias_combined = excess + raw_bias so the waterfall "Excess / Bias" bar shows the
    # net supplementary term, matching the ODE (which adds both _RHO_EXCESS_DK_K + rho_bias).
    excess = np.full_like(sol.t, _RHO_EXCESS_DK_K)
    bias_combined = np.full_like(sol.t, rho_bias + _RHO_EXCESS_DK_K)
    total = ext + doppler + moderator + xe + sm + boron + void_arr + bias_combined
    return {
        "external": ext,
        "doppler": doppler,
        "moderator": moderator,
        "xenon": xe,
        "samarium": sm,
        "boron": boron,
        "void": void_arr,
        "excess": excess,
        "bias": bias_combined,   # combined — waterfall reads this key; always > 0 at criticality
        "total": total,
    }


def _pwr_rhs_pi(
    t: float,
    y_aug: np.ndarray,
    p_setpoint_func: Callable[[float], float],
    rho_bias: float,
    flow_frac_func: Callable[[float], float],
    boron_func: Callable[[float], float],
) -> np.ndarray:
    """
    Augmented 14-state PWR RHS with PI load-following controller. Eq LF.1

    State layout: [n, C1..C6, T_fuel, T_cool, I, Xe, Pm, Sm, eps_I]
    Index 0-12: standard PWR state (see config.py PWR_STATE_LEN).
    Index 13: eps_I = integral of (P_set - n) dt [s · power-fraction]

    rho_ext(t) = K_P*(P_set(t) - n) + K_I*eps_I   (Eq LF.1 proportional + integral)

    The setpoint is a callable of time so the same controller tracks both a
    constant target and a time-varying daily manoeuvre profile P_set(t).

    Anti-windup: rho_ext clipped to (-5*beta, +0.99*beta) to prevent prompt
    supercriticality or over-cooling shutdown.

    Args:
        t:                time [s]
        y_aug:            length-14 augmented state vector
        p_setpoint_func:  callable t -> power setpoint [fraction of rated]
        rho_bias:         criticality bias [dk/k]
        flow_frac_func:   callable t -> flow fraction of MDOT_RATED [dimensionless]
        boron_func:       callable t -> boron [ppm]

    Returns:
        dy/dt: length-14 derivative vector
    """
    y = y_aug[:PWR_STATE_LEN]
    eps_I = float(y_aug[PWR_STATE_LEN])

    n = float(y[IDX_N])
    error = float(p_setpoint_func(t)) - n

    # Eq LF.1: PI controller — compute rho_ext from error + integral state
    rho_ext = K_P_LOAD_FOLLOW * error + K_I_LOAD_FOLLOW * eps_I
    # Anti-windup: keep rho_ext within physically meaningful range
    rho_ext = max(-5.0 * BETA_TOTAL, min(0.99 * BETA_TOTAL, rho_ext))

    dy_base = _pwr_rhs(
        t, y, lambda _t: rho_ext, rho_bias,
        flow_frac_func, boron_func,
        lambda _t: 0.0, lambda _t: 1.0,
    )

    dy_aug = np.empty(PWR_STATE_LEN + 1)
    dy_aug[:PWR_STATE_LEN] = dy_base
    dy_aug[PWR_STATE_LEN] = error   # d(eps_I)/dt = error = P_set - n
    return dy_aug


def run_pwr_short_load_follow(
    t_span: tuple[float, float],
    y0: np.ndarray,
    p_setpoint: float,
    rho_bias: float = 0.0,
    mdot_kg_s: float = MDOT_RATED,
    B_ppm: float = B_REF,
    t_eval: np.ndarray | None = None,
) -> Any:
    """
    Integrate PWR short-scale with PI load-following controller. Eq LF.1

    Uses a 14-state augmented ODE where the 14th state is the PI integral
    error term eps_I.  Making eps_I an ODE state ensures the Radau solver
    tracks it accurately under adaptive step-size control.

    Phase 4 validation: starting from 80 % steady state with p_setpoint=1.0
    shows power ramp and visible Xe-135 transient dynamics.

    Args:
        t_span:      (t0, tf) integration interval [s]
        y0:          length-13 initial PWR state (from build_steady_state)
        p_setpoint:  power setpoint [dimensionless fraction of rated]
        rho_bias:    criticality bias [dk/k] (from build_steady_state)
        mdot_kg_s:   coolant mass flow [kg/s]
        B_ppm:       dissolved boron [ppm]
        t_eval:      optional output times [s]

    Returns:
        sol: OdeResult; sol.y has shape (14, n_pts).
             sol.y[:13, :] — standard PWR state (n, C1..C6, T_fuel, T_cool, I, Xe, Pm, Sm)
             sol.y[13, :]  — PI integrator state eps_I [s · fraction]

    Raises:
        ValueError:   if y0 is not length 13
        RuntimeError: if the Radau integration fails
    """
    _const_setpoint: Callable[[float], float] = (lambda s: lambda t: s)(float(p_setpoint))
    return run_pwr_short_load_follow_profile(
        t_span,
        y0,
        _const_setpoint,
        rho_bias=rho_bias,
        mdot_kg_s=mdot_kg_s,
        B_ppm=B_ppm,
        t_eval=t_eval,
    )


def run_pwr_short_load_follow_profile(
    t_span: tuple[float, float],
    y0: np.ndarray,
    p_setpoint_func: Callable[[float], float],
    rho_bias: float = 0.0,
    mdot_kg_s: float = MDOT_RATED,
    B_ppm: float = B_REF,
    t_eval: np.ndarray | None = None,
) -> Any:
    """
    Integrate PWR short-scale with a PI controller following P_set(t). Eq LF.1

    Generalizes run_pwr_short_load_follow to a *time-varying* power setpoint so
    a full daily grid manoeuvre (e.g. the 12-3-6-3 reference cycle) can be tracked
    in one integration.  Uses the same 14-state augmented ODE (13 PWR states +
    PI integral error) integrated with Radau, so the load-follow xenon transient
    (build-up during the low plateau, burn-out on the return to full power) is
    resolved from the full Xe/I Bateman equations rather than an equilibrium.

    Args:
        t_span:           (t0, tf) integration interval [s]
        y0:               length-13 initial PWR state (from build_steady_state)
        p_setpoint_func:  callable t -> power setpoint [fraction of rated]
        rho_bias:         criticality bias [dk/k] (from build_steady_state)
        mdot_kg_s:        coolant mass flow [kg/s]
        B_ppm:            dissolved boron [ppm]
        t_eval:           optional output times [s]

    Returns:
        sol: OdeResult; sol.y has shape (14, n_pts).
             sol.y[:13, :] — standard PWR state (n, C1..C6, T_fuel, T_cool, I, Xe, Pm, Sm)
             sol.y[13, :]  — PI integrator state eps_I [s · fraction]

    Raises:
        ValueError:   if y0 is not length 13
        RuntimeError: if the Radau integration fails
    """
    if len(y0) != PWR_STATE_LEN:
        raise ValueError(f"y0 must have length {PWR_STATE_LEN}, got {len(y0)}")

    y0_aug = np.append(y0, 0.0)   # eps_I starts at 0

    # Build constant callables from the scalar args (_pwr_rhs_pi expects callables).
    _frac: float = mdot_kg_s / MDOT_RATED
    _flow_frac_func: Callable[[float], float] = (lambda f: lambda t: f)(_frac)
    _boron_func: Callable[[float], float] = (lambda b: lambda t: b)(float(B_ppm))

    sol = solve_ivp(
        _pwr_rhs_pi,
        t_span,
        y0_aug,
        method=ODE_METHOD,
        rtol=ODE_RTOL,
        atol=ODE_ATOL,
        args=(p_setpoint_func, rho_bias, _flow_frac_func, _boron_func),
        dense_output=True,
        t_eval=t_eval,
    )
    if not sol.success:
        raise RuntimeError(
            f"PWR load-follow integration failed at t={sol.t[-1]:.1f}s: {sol.message}"
        )
    return sol


# ---------------------------------------------------------------------------
# ODE steady snapshot — single source of truth for PWR KPIs (Refinement Phase 2)
# ---------------------------------------------------------------------------

def reactivity_from_state(
    y: np.ndarray,
    *,
    B_ppm: float,
    rho_ext: float,
    rho_bias: float,
) -> dict[str, float]:
    """
    Single-point reactivity budget matching the ODE RHS / reactivity_components. Eq I.1.1c

    Args:
        y: length-13 PWR state vector
        B_ppm: soluble boron concentration [ppm]
        rho_ext: external (rod) reactivity [dk/k]
        rho_bias: criticality bias used with this state [dk/k]

    Returns:
        dict of scalars [dk/k]: external, doppler, moderator, xenon, samarium, boron,
        void, excess, bias, total.  'bias' = rho_bias + _RHO_EXCESS_DK_K (waterfall key);
        'total' excludes the raw 'excess' key (same convention as reactivity_components).
    """
    if len(y) != PWR_STATE_LEN:
        raise ValueError(f"y must have length {PWR_STATE_LEN}, got {len(y)}")

    T_fuel = float(y[IDX_TFUEL])
    T_cool = float(y[IDX_TCOOL])
    Xe = float(y[IDX_XE])
    Sm = float(y[IDX_SM])
    B = float(B_ppm)
    rho_ext_f = float(rho_ext)
    rho_bias_f = float(rho_bias)

    doppler = float(kinetics.doppler_feedback(T_fuel))
    moderator = float(kinetics.moderator_feedback(T_cool, B_ppm=B))
    xe = float(xenon.xenon_reactivity(Xe))
    sm = float(samarium.samarium_reactivity(Sm))
    boron = float(kinetics.boron_reactivity(B))

    if T_cool >= SAT_TEMP_PRIMARY_C:
        void_pct = min(
            100.0,
            CP_COOLANT * (T_cool - SAT_TEMP_PRIMARY_C) / (LATENT_HEAT_KJ_KG * 1000.0) * 100.0,
        )
    else:
        void_pct = 0.0
    void_arr = float(ALPHA_VOID * void_pct)

    excess = float(_RHO_EXCESS_DK_K)
    bias_combined = rho_bias_f + excess
    total = rho_ext_f + doppler + moderator + xe + sm + boron + void_arr + bias_combined
    return {
        "external": rho_ext_f,
        "doppler": doppler,
        "moderator": moderator,
        "xenon": xe,
        "samarium": sm,
        "boron": boron,
        "void": void_arr,
        "excess": excess,
        "bias": bias_combined,
        "total": total,
    }


@dataclass(frozen=True)
class OdeSteadySnapshot:
    """ODE-equilibrium PWR snapshot for KPIs / critical searches (no solve_ivp)."""

    y0: np.ndarray
    rho_bias: float
    power_fraction: float
    B_ppm: float
    mdot_kg_s: float
    rod_fraction: float
    rho_ext: float
    comps: dict[str, float]
    force_critical: bool

    @property
    def rho_net_dk_k(self) -> float:
        return float(self.comps["total"])

    @property
    def rho_net_pcm(self) -> float:
        return self.rho_net_dk_k * 1e5

    @property
    def k_eff(self) -> float:
        rho = self.rho_net_dk_k
        if rho >= 1.0:
            return 1e6
        return 1.0 / (1.0 - rho)

    @property
    def T_fuel_C(self) -> float:
        return float(self.y0[IDX_TFUEL])

    @property
    def T_cool_C(self) -> float:
        return float(self.y0[IDX_TCOOL])

    @property
    def Xe(self) -> float:
        return float(self.y0[IDX_XE])

    @property
    def Sm(self) -> float:
        return float(self.y0[IDX_SM])

    def comps_pcm(self) -> dict[str, float]:
        """Per-component reactivity [pcm] for ledger / waterfall display."""
        return {k: float(v) * 1e5 for k, v in self.comps.items()}


def ode_steady_snapshot(
    power_fraction: float,
    *,
    B_ppm: float = B_REF,
    mdot_kg_s: float = MDOT_RATED,
    rod_fraction: float = 0.0,
    force_critical: bool = False,
) -> OdeSteadySnapshot:
    """
    Build an ODE-consistent steady snapshot at the given operating point.

    Uses build_steady_state (algebraic equilibrium of the 13-state twin) plus the
    same reactivity assembly as the ODE RHS. No solve_ivp.

    Args:
        power_fraction: thermal power / rated [dimensionless]
        B_ppm: soluble boron [ppm]
        mdot_kg_s: coolant mass flow [kg/s]
        rod_fraction: control-rod insertion fraction [0–1]
        force_critical: passed to build_steady_state (False → physical net ρ)

    Returns:
        OdeSteadySnapshot with y0, bias, comps, and derived k_eff / temps.
    """
    pf = max(0.0, float(power_fraction))
    y0, rho_bias = build_steady_state(
        pf, B_ppm=float(B_ppm), mdot_kg_s=float(mdot_kg_s), force_critical=force_critical,
    )
    rho_ext = rod_worth_dk_k(float(rod_fraction))
    comps = reactivity_from_state(
        y0, B_ppm=float(B_ppm), rho_ext=rho_ext, rho_bias=rho_bias,
    )
    return OdeSteadySnapshot(
        y0=y0,
        rho_bias=rho_bias,
        power_fraction=pf,
        B_ppm=float(B_ppm),
        mdot_kg_s=float(mdot_kg_s),
        rod_fraction=float(max(0.0, min(1.0, rod_fraction))),
        rho_ext=rho_ext,
        comps=comps,
        force_critical=force_critical,
    )


_PWR_CRIT_SEARCH_MAX: float = 3.0


def find_critical_power_fraction(
    *,
    B_ppm: float,
    flow_frac: float,
    rod_fraction: float,
    p_max: float = _PWR_CRIT_SEARCH_MAX,
) -> tuple[float, bool]:
    """
    Thermal power fraction where ODE net reactivity = 0 (k = 1).

    Args:
        B_ppm: soluble boron [ppm]
        flow_frac: coolant flow / rated [dimensionless]
        rod_fraction: rod insertion fraction [0–1]
        p_max: upper search bound [dimensionless power]

    Returns:
        (p_crit, capped): power fraction at ρ_net=0; capped=True if still supercritical at p_max
    """
    mdot = float(flow_frac) * MDOT_RATED

    def residual(p: float) -> float:
        return ode_steady_snapshot(
            p, B_ppm=B_ppm, mdot_kg_s=mdot, rod_fraction=rod_fraction, force_critical=False,
        ).rho_net_pcm

    rho_at_zero = residual(0.0)
    rho_at_rated = residual(1.0)

    if rho_at_zero <= 0.0:
        return 0.0, False
    if rho_at_rated <= 0.0:
        return float(brentq(residual, 0.0, 1.0, xtol=1e-4)), False

    rho_at_max = residual(p_max)
    if rho_at_max <= 0.0:
        return float(brentq(residual, 1.0, p_max, xtol=1e-4)), False
    return float(p_max), True


def find_critical_boron_ppm(
    power_fraction: float,
    *,
    flow_frac: float,
    rod_fraction: float,
    B_lo: float = 0.0,
    B_hi: float = 2000.0,
) -> tuple[float | None, str]:
    """
    Critical boron [ppm] at fixed power / rods / flow via ODE snapshot ρ_net = 0.

    Returns:
        (B_crit, status) with status in {ok, infeasible_subcritical, infeasible_supercritical}
    """
    mdot = float(flow_frac) * MDOT_RATED
    pf = float(power_fraction)

    def residual(B: float) -> float:
        return ode_steady_snapshot(
            pf, B_ppm=B, mdot_kg_s=mdot, rod_fraction=rod_fraction, force_critical=False,
        ).rho_net_pcm

    r_lo = residual(B_lo)
    r_hi = residual(B_hi)
    if abs(r_lo) < 1.0:
        return float(B_lo), "ok"
    if abs(r_hi) < 1.0:
        return float(B_hi), "ok"
    if r_lo < 0.0:
        return None, "infeasible_subcritical"
    if r_hi > 0.0:
        return None, "infeasible_supercritical"
    return float(brentq(residual, B_lo, B_hi)), "ok"


def find_critical_rod_fraction_ode(
    power_fraction: float,
    *,
    B_ppm: float,
    flow_frac: float,
) -> tuple[float | None, str]:
    """
    Critical rod insertion fraction at fixed power / boron / flow (ODE ρ_net = 0).
    """
    mdot = float(flow_frac) * MDOT_RATED
    pf = float(power_fraction)

    def residual(f: float) -> float:
        return ode_steady_snapshot(
            pf, B_ppm=B_ppm, mdot_kg_s=mdot, rod_fraction=f, force_critical=False,
        ).rho_net_pcm

    r0 = residual(0.0)
    r1 = residual(1.0)
    if abs(r0) < 1.0:
        return 0.0, "ok"
    if abs(r1) < 1.0:
        return 1.0, "ok"
    if r0 < 0.0:
        return None, "infeasible_subcritical"
    if r1 > 0.0:
        return None, "infeasible_supercritical"
    return float(brentq(residual, 0.0, 1.0)), "ok"


def floored_fission_power_fraction(sol: Any) -> np.ndarray:
    """
    Return the fission power fraction n(t) from a PWR short-scale ODE solution,
    consistently floored at 0.0 (Phase D.5).

    Radau can undershoot n by ~1e-15 after deep SCRAM/SBO; flooring consistently
    prevents display or downstream validity checks from flipping on numerical sign.
    """
    return np.maximum(np.asarray(sol.y[IDX_N], dtype=float), 0.0)


def snapshot_from_ode_result(
    sol: Any,
    *,
    rho_bias: float,
    B_ppm: float,
    rho_ext_func: RhoExtFunc | None = None,
    boron_func: Callable[[float], float] | None = None,
    t_idx: int = -1,
) -> dict[str, float]:
    """
    Reactivity components [dk/k] at one sample of a solved trajectory.

    Used so post-scenario KPI tiles share the same ρ definition as the charts.
    """
    comps = reactivity_components(
        sol, rho_ext_func=rho_ext_func, rho_bias=rho_bias, B_ppm=B_ppm, boron_func=boron_func,
    )
    return {k: float(np.asarray(v)[t_idx]) for k, v in comps.items()}
