# solvers/msr_short.py — MSR MICRO/MESO integrator (seconds to hours).
# Assembles the full length-18 MSR state vector and integrates the complete ODE system:
# circulating-fuel 6-group kinetics (in-core + in-loop precursors), 3-node flowing-fuel
# thermal, prompt fuel-salt + delayed graphite feedback, off-gas Xe/I Bateman.
# All solve_ivp calls: method='Radau', rtol=1e-6, atol=1e-9 (MSRSpec.md §3, INV-M7).
# Raises RuntimeError if sol.success is False.
# Spec ref: MSRSpec.md [M-1]..[M-9]; gate M6.

from __future__ import annotations

from typing import Any, Callable

import numpy as np
from scipy.integrate import solve_ivp

from config import (
    CP_SALT_MSR,
    EPS_STRIP_MSR,
    FLOW_FRACTION_NOMINAL,
    GAMMA_GRAPH_HEAT_MSR,
    MDOT_SALT_MSR,
    MSR_FUEL_CYCLE_DEFAULT,
    MSR_IDX_CC,
    MSR_IDX_CL,
    MSR_IDX_I,
    MSR_IDX_N,
    MSR_IDX_TFUEL,
    MSR_IDX_TGRAPH,
    MSR_IDX_THX,
    MSR_IDX_XE,
    MSR_STATE_LEN,
    ODE_ATOL,
    ODE_METHOD,
    ODE_RTOL,
    P_RATED_MSR_TH,
    R_FG_MSR,
    T_FUEL_REF_MSR,
)
from physics.msr import feedback, kinetics, thermal, xenon

RhoExtFunc = Callable[[float], float]


def make_rod_step(t_step_s: float, delta_rho: float) -> RhoExtFunc:
    """External-reactivity schedule for a single control-rod step. Returns delta_rho for t>=t_step."""
    return lambda t: delta_rho if t >= t_step_s else 0.0


def _msr_rhs(
    t: float,
    y: np.ndarray,
    rho_ext_func: RhoExtFunc,
    rho_bias: float,
    flow_frac_func: Callable[[float], float],
    q_secondary_func: Callable[[float], float],
    fuel_cycle: str,
    eps_strip: float,
) -> np.ndarray:
    """Right-hand side of the length-18 MSR short-scale ODE. Spec [M-1]..[M-9].

    Drivers evaluated at the integrator's current t:
      rho_ext_func(t)     — external/control reactivity [dk/k]
      flow_frac_func(t)   — pump/flow fraction f_flow [dimensionless]
      q_secondary_func(t) — secondary-loop heat removal (the load) [W]
    """
    n = y[MSR_IDX_N]
    C_core = y[MSR_IDX_CC]
    C_loop = y[MSR_IDX_CL]
    T_fuel = y[MSR_IDX_TFUEL]
    T_graph = y[MSR_IDX_TGRAPH]
    T_hx = y[MSR_IDX_THX]
    I = y[MSR_IDX_I]
    Xe = y[MSR_IDX_XE]

    f_flow = flow_frac_func(t)
    Q_sec = q_secondary_func(t)

    P_W = thermal.fission_power(n)
    phi = xenon.flux(n)

    # Total reactivity [M-7]: prompt fuel + delayed graphite + xenon (Sm frozen on short scale).
    rho_fuel = feedback.fuel_salt_feedback(T_fuel)
    rho_graph = feedback.graphite_feedback(T_graph)
    rho_xe = xenon.xenon_reactivity(Xe)
    rho = (
        feedback.total_reactivity(rho_ext_func(t), rho_fuel, rho_graph, rho_xe, rho_sm=0.0)
        + rho_bias
    )

    dn, dCc, dCl = kinetics.circulating_kinetics(n, C_core, C_loop, rho, f_flow, fuel_cycle)
    dT_fuel, dT_graph, dT_hx = thermal.thermal_derivatives(T_fuel, T_graph, T_hx, P_W, Q_sec, f_flow)
    dI, dXe = xenon.xenon_iodine_offgas(I, Xe, phi, eps_strip=eps_strip)

    dy = np.empty(MSR_STATE_LEN)
    dy[MSR_IDX_N] = dn
    dy[MSR_IDX_CC] = dCc
    dy[MSR_IDX_CL] = dCl
    dy[MSR_IDX_TFUEL] = dT_fuel
    dy[MSR_IDX_TGRAPH] = dT_graph
    dy[MSR_IDX_THX] = dT_hx
    dy[MSR_IDX_I] = dI
    dy[MSR_IDX_XE] = dXe
    return dy


def build_steady_state_msr(
    power_fraction: float = 1.0,
    f_flow: float = FLOW_FRACTION_NOMINAL,
    fuel_cycle: str = MSR_FUEL_CYCLE_DEFAULT,
    eps_strip: float = EPS_STRIP_MSR,
) -> tuple[np.ndarray, float]:
    """
    Build a self-consistent critical steady state and its reactivity bias. Spec [M-1]..[M-9].

    Every state variable is set to its equilibrium value; rho_bias is chosen so
    ρ_net(t=0) = Δβ_circ (critical for circulating fuel). The fuel-salt temperature
    is the reference (ρ_fuel = 0) — that is the definition of the nominal operating point.

    Args:
        power_fraction: initial power fraction n0 [dimensionless], in (0, 1]
        f_flow:         pump/flow fraction [dimensionless]
        fuel_cycle:     ENRICHED_U or THORIUM [M-18]
        eps_strip:      off-gas strip efficiency [dimensionless]
    Returns:
        (y0, rho_bias): length-18 state and the calibrated criticality plug [dk/k]
    """
    n0 = power_fraction
    P0 = P_RATED_MSR_TH * n0
    phi0 = xenon.flux(n0)

    C_core0, C_loop0 = kinetics.precursor_equilibrium(n0, f_flow, fuel_cycle)
    T_fuel0 = T_FUEL_REF_MSR
    dT_core = n0 * P_RATED_MSR_TH / (MDOT_SALT_MSR * CP_SALT_MSR)   # steady core ΔT at n0
    T_hx0 = T_fuel0 - dT_core
    # Graphite equilibrium: (T_fuel−T_graph)/R = −P_graph  ⇒  T_graph = T_fuel + P_graph·R
    T_graph0 = T_fuel0 + GAMMA_GRAPH_HEAT_MSR * P0 * R_FG_MSR
    I0 = xenon.iodine_equilibrium(phi0)
    Xe0 = xenon.xenon_equilibrium(phi0, eps_strip=eps_strip)

    y0 = np.empty(MSR_STATE_LEN)
    y0[MSR_IDX_N] = n0
    y0[MSR_IDX_CC] = C_core0
    y0[MSR_IDX_CL] = C_loop0
    y0[MSR_IDX_TFUEL] = T_fuel0
    y0[MSR_IDX_TGRAPH] = T_graph0
    y0[MSR_IDX_THX] = T_hx0
    y0[MSR_IDX_I] = I0
    y0[MSR_IDX_XE] = Xe0

    rho_static = feedback.total_reactivity(
        0.0,
        feedback.fuel_salt_feedback(T_fuel0),          # 0 at reference
        feedback.graphite_feedback(T_graph0),          # small (gamma-heat offset)
        xenon.xenon_reactivity(Xe0),
        rho_sm=0.0,
    )
    # Circulating-fuel criticality condition: dn/dt = 0 at precursor equilibrium requires
    # ρ_net = β − β_eff = Δβ_circ (the circulation loss must be compensated by built-in
    # excess reactivity — analogous to the PWR fresh-fuel excess). So bias so ρ_net(0) = Δβ_circ.
    dbeta_circ = kinetics.circulation_loss_pcm(f_flow, fuel_cycle) * 1e-5   # [dk/k]
    rho_bias = dbeta_circ - rho_static                 # ρ_net(0) = Δβ_circ (critical)
    return y0, rho_bias


def run_msr_short(
    t_span: tuple[float, float],
    y0: np.ndarray,
    rho_ext_func: RhoExtFunc | None = None,
    rho_bias: float = 0.0,
    *,
    flow_frac_func: Callable[[float], float] | None = None,
    q_secondary_func: Callable[[float], float] | None = None,
    fuel_cycle: str = MSR_FUEL_CYCLE_DEFAULT,
    eps_strip: float = EPS_STRIP_MSR,
    f_flow: float = FLOW_FRACTION_NOMINAL,
    t_eval: np.ndarray | None = None,
) -> Any:
    """
    Integrate the MSR short-scale 18-state ODE with Radau. Spec [M-1]..[M-9], INV-M7.

    Args:
        t_span:           (t0, tf) [s]
        y0:               length-18 initial state (from build_steady_state_msr)
        rho_ext_func:     external/control reactivity schedule ρ_ext(t) [dk/k]; None → 0
        rho_bias:         constant criticality bias [dk/k]
        flow_frac_func:   pump/flow fraction f_flow(t); None → constant f_flow
        q_secondary_func: secondary heat removal Q(t) [W]; None → steady demand = P_rated·n0
        fuel_cycle:       ENRICHED_U or THORIUM [M-18]
        eps_strip:        off-gas strip efficiency [dimensionless]
        f_flow:           constant flow fraction used when flow_frac_func is None
        t_eval:           optional output times [s]
    Returns:
        sol: scipy OdeResult (dense_output enabled).
    Raises:
        ValueError:   if y0 is not length 18
        RuntimeError: if the integration fails
    """
    if len(y0) != MSR_STATE_LEN:
        raise ValueError(f"y0 must have length {MSR_STATE_LEN}, got {len(y0)}")

    if rho_ext_func is None:
        rho_ext_func = lambda t: 0.0  # noqa: E731
    if flow_frac_func is None:
        flow_frac_func = (lambda f: lambda t: f)(float(f_flow))
    if q_secondary_func is None:
        # Default load = fission power at the initial power fraction (holds equilibrium).
        _q0 = P_RATED_MSR_TH * float(y0[MSR_IDX_N])
        q_secondary_func = (lambda q: lambda t: q)(_q0)

    _dynamic = (flow_frac_func is not None) or (q_secondary_func is not None)
    _max_step = 0.1 if _dynamic else np.inf

    sol = solve_ivp(
        _msr_rhs,
        t_span,
        y0,
        method=ODE_METHOD,
        rtol=ODE_RTOL,
        atol=ODE_ATOL,
        args=(rho_ext_func, rho_bias, flow_frac_func, q_secondary_func, fuel_cycle, eps_strip),
        dense_output=True,
        t_eval=t_eval,
        max_step=_max_step,
    )
    if not sol.success:
        raise RuntimeError(f"MSR short-scale integration failed at t={sol.t[-1]:.4f}s: {sol.message}")
    return sol


def reactivity_components(
    sol: Any,
    rho_ext_func: RhoExtFunc | None = None,
    rho_bias: float = 0.0,
) -> dict[str, np.ndarray]:
    """
    Replay a solved trajectory into per-component reactivity time series [pcm]. Spec [M-7].

    Single source of truth for MSR reactivity diagnostics — the same physics the RHS uses,
    replayed over the stored trajectory. Keeps physics out of the UI.

    Returns:
        dict of arrays keyed 'external', 'fuel', 'graphite', 'xenon', 'bias', 'total' [pcm].
    """
    if rho_ext_func is None:
        rho_ext_func = lambda t: 0.0  # noqa: E731
    T_fuel = sol.y[MSR_IDX_TFUEL]
    T_graph = sol.y[MSR_IDX_TGRAPH]
    Xe = sol.y[MSR_IDX_XE]

    ext = np.array([rho_ext_func(t) for t in sol.t])
    fuel = np.array([feedback.fuel_salt_feedback(tf) for tf in T_fuel])
    graph = np.array([feedback.graphite_feedback(tg) for tg in T_graph])
    xe = np.array([xenon.xenon_reactivity(x) for x in Xe])
    bias = np.full_like(sol.t, rho_bias)
    total = ext + fuel + graph + xe + bias
    return {
        "external": ext * 1e5,
        "fuel": fuel * 1e5,
        "graphite": graph * 1e5,
        "xenon": xe * 1e5,
        "bias": bias * 1e5,
        "total": total * 1e5,
    }
