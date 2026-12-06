# helion/core/pulse_solver.py — Time-resolved FRC pulse ODE integrator (3E).
# Mirrors solvers/short_scale.py (PWR 13-state Radau solver) at the Helion level.
# Upgraded from 3-state [W, N_D, N_He3] to 8-state covering formation→expansion.
# All solve_ivp calls: method='Radau', rtol=1e-6, atol=1e-9 (Assumption A2).
# Spec refs: Eqs II.1.2 (plasma energy balance ODE), II.1.4 (adiabatic compression),
#            II.2.1 (fuel depletion ODE), II.2.3 (D-D side reactions).

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.integrate import solve_ivp

from helion.config import (
    E_DD_HE3N_J,
    E_DD_TP_J,
    E_DHE3_J,
    E_DT_ALPHA_J,
    HELION_N_D_INIT,
    HELION_N_HE3_INIT,
    HELION_N_REF_CM3,
    HELION_P_HEAT_W,
    HELION_T_PRE_KEV,
    HELION_TAU_E_S,
    HELION_VOLUME_CM3,
    HELION_Z_EFF_0,
    K_BETA,
    KEV_TO_J,
)
from helion.physics.losses import p_bremsstrahlung
from helion.physics.reactivity import (
    bosch_hale_sigma_v,
    bosch_hale_sigma_v_dd_he3n,
    bosch_hale_sigma_v_dd_tp,
    bosch_hale_sigma_v_dt,
    dd_branching_tp,
)

# ── ODE state vector layout — length 8 ────────────────────────────────────────
# Upgraded from 3-state (W, N_D, N_He3) for 3E.
# Do NOT reorder without updating all consumers.
STATE_LEN: int = 8

IDX_W: int = 0       # plasma thermal energy [J]
IDX_N_D: int = 1     # deuterium atom count [atoms]
IDX_N_HE3: int = 2   # He-3 atom count [atoms]
IDX_N_T: int = 3     # net tritium: produced by D-D T+p, consumed by D-T burn [atoms]
IDX_N_N: int = 4     # cumulative neutrons: D-D He3+n branch + D-T burn [count]
IDX_V: int = 5       # plasma volume [cm³]
IDX_E_HEAT: int = 6  # cumulative energy input (compression + heating) [J]
IDX_E_ELEC: int = 7  # cumulative recovered electricity via DEC [J]

# ODE solver settings (Assumption A2)
_ODE_METHOD = "Radau"
_ODE_RTOL = 1e-6
_ODE_ATOL = 1e-9

# Compression drive: treat V·B_drive = const (APPROXIMATION — see note in B_drive_func)
# Charged-particle fraction for D-D He3+n branch: neutron carries ~75% of 3.27 MeV
_F_CHARGED_DD_HE3N: float = 0.25

_SQRT_2PI: float = math.sqrt(2.0 * math.pi)
_TANH_SHARP: float = 4.0   # tanh sharpness: ramp is ~99% complete within the ramp window


# ── Smooth B profile helper ────────────────────────────────────────────────────

def _tanh_ramp(t: float, t0: float, t1: float, v0: float, v1: float) -> tuple[float, float]:
    """
    Smooth tanh ramp from v0 at t0 to v1 at t1. Returns (value, dvalue/dt).

    Uses atanh-normalised scaling so the ramp traverses ~99% of the range within [t0, t1].
    Avoids step discontinuities in the ODE driver (3E.5 smooth compression transitions).

    Args:
        t:  current time [s]
        t0: ramp start time [s]
        t1: ramp end time [s]
        v0: value at start
        v1: value at end

    Returns:
        (v, dvdt): interpolated value and its time derivative
    """
    if t1 <= t0:
        return v1, 0.0
    # Normalise so tanh(SHARP) ≈ 1 at t=t1 and tanh(-SHARP) ≈ -1 at t=t0
    tau = (t1 - t0) / (2.0 * _TANH_SHARP)
    t_mid = 0.5 * (t0 + t1)
    x = (t - t_mid) / tau
    th = math.tanh(x)
    f = 0.5 * (1.0 + th)            # 0 → 1 as t goes t0 → t1
    df_dt = 0.5 / tau * (1.0 - th * th)  # sech²(x)/tau
    return v0 + (v1 - v0) * f, (v1 - v0) * df_dt


# ── 3E.1: Magnet drive profile ─────────────────────────────────────────────────

def B_drive_func(t: float, params: dict) -> tuple[float, float]:
    """
    Smooth magnetic field drive profile B(t) and dB/dt. 3E.1

    Direct analog of rho_ext_func(t) for the PWR: an external drive that
    parameterises compression (B rising) → burn hold (B peak) → expansion (B falling).

    B_drive is a normalised compression field, not the physical confinement field;
    the β=1 physical field is reported separately in the UI (B_at_beta1).

    APPROXIMATION: plasma volume follows V·B_drive = const (flux-conservation model).
    Actual FRC compression has complex reversed-field topology; this is a 0-D surrogate.

    Stages (all transitions smooth via tanh ramps — 3E.5):
      [0,        t_comp_start):  B = B_guide   (pre-compression, merge settling)
      [t_comp_start, t_comp_end): B ramps B_guide → B_peak  (compression)
      [t_comp_end,  t_burn_end):  B = B_peak   (burn hold)
      [t_burn_end,  t_end):       B ramps B_peak → B_guide  (expansion / DEC recovery)
      [t_end,       ∞):           B = B_guide

    Parameterised by (mapping from UI sliders — see single_pulse.build_params):
      magnet strength  → B_peak / B_guide = ε = (T_post/T_pre)^(3/2)
      pulse speed      → t_comp_end − t_comp_start (faster T_pre → shorter ramp)
      pulse offset     → t_comp_start_s (asymmetric end timing: shifts when compression begins)

    Args:
        t:      current time [s]
        params: dict with keys B_guide_T, B_peak_T, t_comp_start_s,
                t_comp_end_s, t_burn_end_s, t_end_s

    Returns:
        B_T:   magnetic drive field [T]  (normalised; not the physical confinement field)
        dBdt:  dB/dt [T/s]
    """
    B_g = params["B_guide_T"]
    B_p = params["B_peak_T"]
    t_cs = params["t_comp_start_s"]
    t_ce = params["t_comp_end_s"]
    t_be = params["t_burn_end_s"]
    t_en = params["t_end_s"]

    if t <= t_cs:
        return B_g, 0.0
    elif t <= t_ce:
        return _tanh_ramp(t, t_cs, t_ce, B_g, B_p)   # compression
    elif t <= t_be:
        return B_p, 0.0                                 # burn hold
    elif t <= t_en:
        return _tanh_ramp(t, t_be, t_en, B_p, B_g)    # expansion
    else:
        return B_g, 0.0


def plot_b_drive(params: dict, output_path: str = "b_drive_profile.html") -> None:
    """
    Plot the B(t) drive profile to file for inspection. 3E.1

    Args:
        params:      params dict as built by single_pulse.build_params
        output_path: output file path (HTML — no extra deps required)
    """
    import plotly.graph_objects as go

    t_end = params["t_end_s"]
    t_arr = np.linspace(0.0, t_end * 1.05, 500)
    B_arr = np.array([B_drive_func(t, params)[0] for t in t_arr])

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=t_arr * 1e3, y=B_arr, mode="lines", name="B_drive"))
    fig.update_layout(
        title="FRC Magnet Drive Profile B(t)",
        xaxis_title="Time [ms]",
        yaxis_title="B_drive [T]  (normalised compression field)",
        template="plotly_dark",
    )
    fig.write_html(output_path)


# ── 3E.2: 8-state ODE right-hand side ─────────────────────────────────────────

def _frc_rhs(t: float, y: np.ndarray, params: dict) -> list[float]:
    """
    Right-hand side of the 8-state FRC pulse ODE. 3E.2

    State: [W, N_D, N_He3, N_T, N_n, V, E_heat, E_elec]

    Physics reused from 3A–3D (no formulas duplicated):
      B_drive_func → compression volume ODE
      bosch_hale_sigma_v → D-He3 fusion power (3A)
      bosch_hale_sigma_v_dd_{tp,he3n} → D-D side reactions (3A)
      p_bremsstrahlung → Eq II.1.2c (3C)
      plasma_energy_rhs logic → Eq II.1.2b (mirror, not import, to avoid import loop)

    Discontinuous stage transitions (flagged per 3E.2 spec):
      # STAGE_TRANSITION: compression starts at t_comp_start_s — B ramp onset
      # STAGE_TRANSITION: burn ends at t_burn_end_s — expansion ramp onset
      Both transitions are smoothed by tanh in B_drive_func (3E.5).

    Smooth merge (3E.5):
      Gaussian energy injection centred at t_merge_s with width sigma_merge_s
      bridges the merge-settling window to the compression ramp.
      Energy magnitude: E_merge_J (set by build_initial_state / single_pulse.run).

    Args:
        t:      current time [s]
        y:      length-8 state vector
        params: pulse parameter dict (see build_params in single_pulse.py)

    Returns:
        dydt: length-8 list of derivatives
    """
    W = y[IDX_W]
    N_D = y[IDX_N_D]
    N_He3 = y[IDX_N_HE3]
    N_T = y[IDX_N_T]
    N_n = y[IDX_N_N]
    V = y[IDX_V]
    E_heat = y[IDX_E_HEAT]
    E_elec = y[IDX_E_ELEC]

    # Guard against negative physical quantities (solver can overshoot at stiff transitions)
    W_pos = max(W, 0.0)
    N_D_pos = max(N_D, 0.0)
    N_He3_pos = max(N_He3, 0.0)
    V_pos = max(V, params["V_0_cm3"] * 1e-4)  # floor at 0.01% initial volume

    # ── Magnet drive (3E.1) ──────────────────────────────────────────────────
    B, dBdt = B_drive_func(t, params)

    # ── Volume ODE: V·B = const (APPROXIMATION: flux conservation) ──────────
    # dV/dt = -(V/B)·dBdt  → V contracts when B rises (compression)
    dV_dt = -(V_pos / B) * dBdt

    # ── Adiabatic compression power exchanged with plasma ───────────────────
    # P_compress = dW/dt|_adiabatic = (2W/3B)·dBdt   [derived from dW = -P·dV and V·B=const]
    # > 0: compressing (energy from magnets into plasma)
    # < 0: expanding  (energy from plasma to magnets, recovered as electricity)
    P_compress = (2.0 * W_pos / (3.0 * B)) * dBdt

    # ── Smooth merge energy injection (3E.5) ─────────────────────────────────
    # Bridges FRC merge kinetic → thermal energy over sigma_merge_s.
    # STAGE_TRANSITION: merge occurs at t_merge_s — Gaussian smooths the abrupt onset.
    t_m = params["t_merge_s"]
    sig_m = params["sigma_merge_s"]
    E_m = params["E_merge_J"]
    if sig_m > 0.0 and E_m > 0.0:
        gauss = math.exp(-0.5 * ((t - t_m) / sig_m) ** 2) / (sig_m * _SQRT_2PI)
        P_merge = E_m * gauss
    else:
        P_merge = 0.0

    # ── Temperature and density from state ───────────────────────────────────
    N_tot = max(N_D_pos + N_He3_pos, 1.0)
    T_keV = W_pos / (1.5 * N_tot * KEV_TO_J)
    n_i = N_tot / V_pos
    n_D = N_D_pos / V_pos
    n_He3 = N_He3_pos / V_pos
    n_e = 1.5 * n_i  # 50/50 D/He3 quasi-neutrality

    # ── Fusion reactions (active once T ≥ Bosch-Hale validity floor) ─────────
    if T_keV >= 0.5:
        sv_DHe3 = bosch_hale_sigma_v(T_keV)
        sv_DD_tp = bosch_hale_sigma_v_dd_tp(T_keV)
        sv_DD_he3n = bosch_hale_sigma_v_dd_he3n(T_keV)
        sv_DT = bosch_hale_sigma_v_dt(T_keV)

        # Energy-dependent D-D branching: T+p fraction grows slightly with T
        f_tp = dd_branching_tp(T_keV)

        # Reaction rates [reactions/s]
        R_DHe3 = n_D * n_He3 * sv_DHe3 * V_pos                  # Eq II.2.1
        R_DD_total = 0.5 * n_D ** 2 * (sv_DD_tp + sv_DD_he3n) * V_pos  # Eq II.2.3 total
        R_DD_tp = R_DD_total * f_tp                               # T+p branch
        R_DD_he3n = R_DD_total * (1.0 - f_tp)                    # He3+n branch

        # D-T secondary burn: tritium bred by D-D re-ignites against deuterium
        N_T_pos = max(y[IDX_N_T], 0.0)
        n_T = N_T_pos / V_pos                                     # tritium density [cm⁻³]
        R_DT = n_D * n_T * sv_DT * V_pos                         # Eq II.2.3 extension

        # Fuel depletion [atoms/s]
        dN_D_dt = -(R_DHe3 + R_DD_tp + R_DD_he3n + R_DT)  # Eq II.2.1a + D-T consumption
        dN_He3_dt = -R_DHe3                                  # Eq II.2.1b
        dN_T_dt = R_DD_tp - R_DT                             # produced by D-D, burned by D-T
        dN_n_dt = R_DD_he3n + R_DT                           # D-D He3+n neutrons + D-T neutrons

        # Fusion power deposited in plasma [W]
        # D+He3→He4+p: all charged (f_charged = 1.0)
        # D+D→T+p:     all charged (f_charged = 1.0)
        # D+D→He3+n:   charged He3 only (~25%); neutron escapes
        # D+T→He4+n:   charged He4 at 3.52 MeV; 14.07 MeV neutron escapes
        P_fus_charged = (
            R_DHe3 * E_DHE3_J
            + R_DD_tp * E_DD_TP_J
            + R_DD_he3n * _F_CHARGED_DD_HE3N * E_DD_HE3N_J
            + R_DT * E_DT_ALPHA_J  # 3.52 MeV He4 deposited; neutron escapes
        )
    else:
        dN_D_dt = dN_He3_dt = dN_T_dt = dN_n_dt = 0.0
        P_fus_charged = 0.0
        R_DHe3 = R_DD_tp = R_DD_he3n = R_DT = 0.0

    # ── Bremsstrahlung and transport losses (Eqs II.1.2b-c) ──────────────────
    # TEMP DIAGNOSTIC: disable_plasma_losses zeros P_brem and P_transport in the
    # W (temperature) ODE RHS to isolate compression heating vs radiative/confinement drain.
    if params.get("disable_plasma_losses", False):
        P_brem = 0.0
        P_transport = 0.0
    else:
        P_brem = p_bremsstrahlung(n_e, T_keV, params["Z_eff"]) * V_pos   # [W]
        P_transport = W_pos / params["tau_E_s"] if params["tau_E_s"] > 0.0 else 0.0

    # ── Auxiliary heating: active during burn window only ─────────────────────
    t_ce = params["t_comp_end_s"]
    t_be = params["t_burn_end_s"]
    P_heat = params["P_heat_W"] if t_ce <= t <= t_be else 0.0

    # ── Plasma energy balance ODE (Eq II.1.2b) ───────────────────────────────
    dW_dt = P_compress + P_merge + P_fus_charged + P_heat - P_brem - P_transport

    # ── Energy accounting ODEs ────────────────────────────────────────────────
    # dE_heat: energy flowing INTO the plasma (compression work input + auxiliary heating)
    dE_heat_dt = max(P_compress, 0.0) + P_merge + P_heat

    # STAGE_TRANSITION: expansion begins at t_burn_end_s — DEC recovery starts here.
    # dE_elec: electricity recovered via direct energy conversion during expansion
    dE_elec_dt = params["eta_direct"] * max(-P_compress, 0.0)

    return [dW_dt, dN_D_dt, dN_He3_dt, dN_T_dt, dN_n_dt, dV_dt, dE_heat_dt, dE_elec_dt]


def derivatives(t: float, y: np.ndarray, params: dict) -> list[float]:
    """
    Public 8-state ODE RHS for the FRC pulse. 3E.2

    Wrapper around _frc_rhs; matches the signature expected by scipy solve_ivp
    and by single_pulse.run().

    Args:
        t:      time [s]
        y:      length-8 state vector [W, N_D, N_He3, N_T, N_n, V, E_heat, E_elec]
        params: pulse parameter dict (see single_pulse.build_params)

    Returns:
        dydt: length-8 list of derivatives
    """
    return _frc_rhs(t, y, params)


# ── Build initial state ────────────────────────────────────────────────────────

def build_initial_state(
    T_pre_keV: float,
    T_post_keV: float,
    N_D: float | None = None,
    N_He3: float | None = None,
    volume_cm3: float | None = None,
) -> tuple[np.ndarray, float]:
    """
    Build initial 8-state vector for a single FRC pulse. Eqs II.1.4a-b, II.1.2a

    The ODE starts at post-formation, pre-merge conditions (T_form < T_pre).
    The Gaussian merge term in _frc_rhs raises temperature to T_pre during the
    merge window; adiabatic compression then raises it to T_post.

    Formation temperature T_form = 5% of T_pre (cold plasma just created).

    Args:
        T_pre_keV:  pre-compression target temperature (post-merge) [keV]
        T_post_keV: target burn temperature after compression [keV]
        N_D:        deuterium atom count [atoms]; None → from HELION_N_REF_CM3
        N_He3:      He-3 atom count [atoms]; None → from HELION_N_REF_CM3
        volume_cm3: initial plasma volume [cm³]; None → HELION_VOLUME_CM3

    Returns:
        y0:         length-8 initial state
        T_post_keV: target post-compression temperature [keV] (echo for caller)
    """
    V_0 = volume_cm3 if volume_cm3 is not None else HELION_VOLUME_CM3
    # Default inventories: 50/50 D/He3 at reference density
    n_pre = HELION_N_REF_CM3
    N_D_0 = N_D if N_D is not None else 0.5 * n_pre * V_0
    N_He3_0 = N_He3 if N_He3 is not None else 0.5 * n_pre * V_0

    # ODE starts at cold formation temperature; merge injects energy to reach T_pre
    T_form_keV = 0.05 * T_pre_keV  # 5% of T_pre (freshly formed FRC)
    W_form = 1.5 * (N_D_0 + N_He3_0) * T_form_keV * KEV_TO_J

    y0 = np.zeros(STATE_LEN)
    y0[IDX_W] = W_form
    y0[IDX_N_D] = N_D_0
    y0[IDX_N_HE3] = N_He3_0
    y0[IDX_N_T] = 0.0
    y0[IDX_N_N] = 0.0
    y0[IDX_V] = V_0
    y0[IDX_E_HEAT] = 0.0
    y0[IDX_E_ELEC] = 0.0

    return y0, T_post_keV


# ── 3E.3: Integrate the pulse ─────────────────────────────────────────────────

def run_pulse(
    t_span: tuple[float, float],
    y0: np.ndarray,
    params: dict,
    t_eval: np.ndarray | None = None,
) -> Any:
    """
    Integrate the 8-state FRC pulse ODE over t_span with Radau. 3E.3

    Matches the PWR solver-wrapper pattern in solvers/short_scale.py:
      - method='Radau', rtol=1e-6, atol=1e-9 (Assumption A2)
      - checks sol.success and raises RuntimeError on failure
      - returns scipy OdeResult with dense_output=True

    Args:
        t_span:  (t0, tf) integration interval [s]
        y0:      length-8 initial state
        params:  pulse parameter dict (see single_pulse.build_params)
        t_eval:  optional output times [s]; if None, solver chooses adaptively

    Returns:
        sol: scipy OdeResult (sol.t, sol.y shape (8, n_pts))

    Raises:
        ValueError:   if y0 length ≠ STATE_LEN
        RuntimeError: if Radau integration fails (sol.success is False)
    """
    if len(y0) != STATE_LEN:
        raise ValueError(f"y0 must have length {STATE_LEN}, got {len(y0)}")

    # Use tighter max_step to resolve the narrow merge Gaussian and B ramp transitions
    sig_m = params.get("sigma_merge_s", 1e-3)
    comp_dur = params["t_comp_end_s"] - params["t_comp_start_s"]
    _max_step = min(sig_m * 0.5, comp_dur * 0.05) if comp_dur > 0 else sig_m * 0.5

    sol = solve_ivp(
        _frc_rhs,
        t_span,
        y0,
        method=_ODE_METHOD,
        rtol=_ODE_RTOL,
        atol=_ODE_ATOL,
        args=(params,),
        dense_output=True,
        t_eval=t_eval,
        max_step=_max_step,
    )
    if not sol.success:
        raise RuntimeError(
            f"FRC pulse integration failed at t={sol.t[-1]*1e3:.3f} ms: {sol.message}"
        )
    return sol


# ── N-pulse integration (stubs for multi-pulse mode) ──────────────────────────

def run_n_pulses(
    n_pulses: int,
    pulse_period_s: float,
    T_pre_keV: float,
    T_post_keV: float,
    pulse_width_s: float,
    *,
    P_heat_W: float = 0.0,
    eta_direct: float = 0.0,
    tau_E_s: float | None = None,
    Z_eff: float | None = None,
    fill: float = 1.0,
    N_D_bulk: float | None = None,
    N_He3_bulk: float | None = None,
) -> dict[str, Any]:
    """
    Time-resolved N-pulse FRC sequence at a fixed repetition rate. Phase 6 (N-pulse mode)

    Each FRC pulse forms a fresh plasma from the gas fill, so every shot follows the
    same compress→burn→expand trajectory (the single-pulse 8-state ODE). This builds
    one representative pulse via single_pulse.run() and tiles it across the rep-rate
    cadence — O(1) Radau solves regardless of n_pulses — concatenating a quiescent
    cool-down gap between shots. The machine BULK fuel reserve depletes pulse-to-pulse;
    if it runs dry the sequence stops early (fuel-limited), mirroring the bulk
    accounting in helion/modes/multi_pulse.run() but with a full plotted time series.

    For cached, scalar per-pulse KPIs (no time series) use helion/modes/multi_pulse.run().

    Args:
        n_pulses:       number of pulses requested
        pulse_period_s: 1/R_pulse [s]; must exceed one pulse's compress→expand duration
        T_pre_keV:      pre-compression ion temperature [keV]
        T_post_keV:     target burn temperature after compression [keV]
        pulse_width_s:  active burn window (hold at peak B) per pulse [s]
        P_heat_W:       auxiliary heating during burn [W]
        eta_direct:     direct conversion efficiency [dimensionless] (user-supplied, A11)
        tau_E_s:        confinement time [s]; None → HELION_TAU_E_S
        Z_eff:          effective charge; None → HELION_Z_EFF_0
        fill:           fill density factor [dimensionless]
        N_D_bulk:       machine D reserve [atoms]; None → HELION_N_D_INIT
        N_He3_bulk:     machine He-3 reserve [atoms]; None → HELION_N_HE3_INIT

    Returns:
        dict with keys:
            t_s, t_ms                 — concatenated time axis [s], [ms]
            T_keV, n_cm3, W_J,
            P_fus_W, B_T, V_cm3       — concatenated trajectories
            pulse_boundaries_s        — [s] array, length n_pulses_run+1
            n_pulses_requested,
            n_pulses_run              — completed shots (< requested ⇒ fuel-limited)
            fuel_limited              — bool
            N_D_bulk_final,
            N_He3_bulk_final          — [atoms] reserve after the last shot
            E_fus_total_J, E_elec_total_J, E_heat_total_J,
            N_neutrons_total, N_tritium_total
            single_pulse_kpis         — KPI dict for the representative shot

    Raises:
        ValueError:   if n_pulses < 1, pulse_period_s ≤ one-pulse duration, or fill ≤ 0
        RuntimeError: if the representative single-pulse Radau integration fails
    """
    # Lazy import to avoid the single_pulse ↔ pulse_solver import cycle.
    from helion.modes import single_pulse as _sp

    if n_pulses < 1:
        raise ValueError(f"n_pulses must be ≥ 1, got {n_pulses}")
    if fill <= 0.0:
        raise ValueError(f"fill must be > 0, got {fill}")

    _N_D_bulk   = float(N_D_bulk)   if N_D_bulk   is not None else HELION_N_D_INIT
    _N_He3_bulk = float(N_He3_bulk) if N_He3_bulk is not None else HELION_N_HE3_INIT

    # One representative fresh-plasma pulse (the only ODE solve performed here).
    rep = _sp.run(
        T_pre_keV, T_post_keV, pulse_width_s,
        P_heat_W=P_heat_W, eta_direct=eta_direct,
        tau_E_s=tau_E_s, Z_eff=Z_eff, fill=fill,
    )
    sol = rep["sol"]
    t_pulse_s = sol.t                       # [s], starts at 0
    t_dur_s = float(t_pulse_s[-1])
    if pulse_period_s <= t_dur_s:
        raise ValueError(
            f"pulse_period_s ({pulse_period_s:.3e} s) must exceed one pulse's "
            f"compress→expand duration ({t_dur_s:.3e} s)"
        )

    # Per-pulse bulk consumption and yields (in-plasma deltas → bulk reserve).
    dN_He3_pp = float(max(sol.y[IDX_N_HE3, 0] - sol.y[IDX_N_HE3, -1], 0.0))
    dN_D_pp   = float(max(sol.y[IDX_N_D,   0] - sol.y[IDX_N_D,   -1], 0.0))
    kp = rep["kpis"]

    # Fuel-limited shot count: how many full pulses the bulk reserve supports.
    n_fuel = n_pulses
    if dN_He3_pp > 0.0:
        n_fuel = min(n_fuel, int(_N_He3_bulk // dN_He3_pp))
    if dN_D_pp > 0.0:
        n_fuel = min(n_fuel, int(_N_D_bulk // dN_D_pp))
    n_run = max(min(n_pulses, n_fuel), 1)   # always render at least the first shot
    fuel_limited = n_run < n_pulses

    # Representative trajectory slices to tile.
    T_rep   = rep["T_keV"]
    n_rep   = rep["n_cm3"]
    W_rep   = sol.y[IDX_W]
    Pfus_rep = rep["P_fus_W"]
    B_rep   = rep["B_T"]
    V_rep   = sol.y[IDX_V]

    # Quiescent cool-down sample closing each period (plasma gone; B at guide field).
    B_guide = rep["params"]["B_guide_T"]

    t_chunks, T_chunks, n_chunks, W_chunks = [], [], [], []
    Pfus_chunks, B_chunks, V_chunks = [], [], []
    for k in range(n_run):
        t0 = k * pulse_period_s
        t_chunks.append(t_pulse_s + t0)
        T_chunks.append(T_rep); n_chunks.append(n_rep); W_chunks.append(W_rep)
        Pfus_chunks.append(Pfus_rep); B_chunks.append(B_rep); V_chunks.append(V_rep)
        # cool-down point at end of the period (quiescent: no plasma, no fusion)
        t_chunks.append(np.array([t0 + pulse_period_s]))
        T_chunks.append(np.array([0.0])); n_chunks.append(np.array([0.0]))
        W_chunks.append(np.array([0.0])); Pfus_chunks.append(np.array([0.0]))
        B_chunks.append(np.array([B_guide])); V_chunks.append(np.array([V_rep[0]]))

    t_s   = np.concatenate(t_chunks)
    T_keV = np.concatenate(T_chunks)
    n_cm3 = np.concatenate(n_chunks)
    W_J   = np.concatenate(W_chunks)
    P_fus = np.concatenate(Pfus_chunks)
    B_T   = np.concatenate(B_chunks)
    V_cm3 = np.concatenate(V_chunks)

    return {
        "t_s":                t_s,
        "t_ms":               t_s * 1e3,
        "T_keV":              T_keV,
        "n_cm3":              n_cm3,
        "W_J":                W_J,
        "P_fus_W":            P_fus,
        "B_T":                B_T,
        "V_cm3":              V_cm3,
        "pulse_boundaries_s": np.arange(n_run + 1) * pulse_period_s,
        "n_pulses_requested": n_pulses,
        "n_pulses_run":       n_run,
        "fuel_limited":       fuel_limited,
        "N_D_bulk_final":     max(_N_D_bulk   - n_run * dN_D_pp,   0.0),
        "N_He3_bulk_final":   max(_N_He3_bulk - n_run * dN_He3_pp, 0.0),
        "E_fus_total_J":      n_run * kp["E_fus_J"],
        "E_elec_total_J":     n_run * kp["E_elec_J"],
        "E_heat_total_J":     n_run * kp["E_heat_J"],
        "N_neutrons_total":   n_run * kp["N_neutrons"],
        "N_tritium_total":    n_run * kp["N_tritium"],
        "single_pulse_kpis":  kp,
    }
