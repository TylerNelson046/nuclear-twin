# solvers/long_scale.py — DAILY, MONTHLY, and YEARLY timescale integrator.
# Timescale rules (from SPEC.md):
#   DAILY / MONTHLY: quasi-static kinetics; analytic Xe/Sm equilibria; burnup ODE active;
#                    materials FROZEN.
#   YEARLY:          same as DAILY/MONTHLY plus materials ODE active (enable_materials=True).
#
# Long-scale state vector (length 4, see config.py LONG_IDX_*):
#   [BU, N_U235, N_Pu239, eta_SG]
#    0   1       2        3
#
# The refueling outage (Section I.3) is simulated in 4 phases:
#   Phase 1-2 (0-22 d):  P=0; ODE advances with phi=0
#   Reset at day 22:     Eqs I.3.3a-c applied to state
#   Phase 3 (22-24 d):   P=0.025
#   Phase 4 (24-30 d):   P ramps from 2.5% at RAMP_RATE (Eq I.3.4)
#
# Boron uses incremental burnup (ΔBU = BU − BU_BOC_ref) so B = B_BOC at every BOC
# regardless of the BU reset history.
#
# All solve_ivp calls: method='Radau', rtol=1e-6, atol=1e-9 (Assumption A2).

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from scipy.integrate import solve_ivp

if TYPE_CHECKING:
    from events.scheduler import EventScheduler

from config import (
    B_EOC_RESIDUAL_PPM,
    BORON_LETDOWN_EQ_SHAPE_EXP,
    BU_EOC_CALIBRATED,
    CYCLE_DAYS,
    DELTA_F_PLUG_DEFAULT,
    ENABLE_BORON_NONLINEAR,
    ENABLE_EOC_COASTDOWN,
    ENABLE_FORCED_LOSS,
    EOC_COASTDOWN_MIN_POWER,
    EOC_COASTDOWN_START_FRAC,
    EQUIL_CYCLE_ONSET,
    ETA_SG_INIT,
    ETA_SG_REPLACE_FRAC,
    F_H,
    FORCED_LOSS_RATE,
    K_SG_DECAY_PER_S,
    K_SG_FOULING_PER_S,
    K_SG_FOULING_TAU_YR,
    LONG_IDX_BU,
    LONG_IDX_ETA_SG,
    LONG_IDX_FLUENCE,
    LONG_IDX_N_PU239,
    LONG_IDX_N_U235,
    LONG_STATE_LEN,
    N_PU239_0,
    N_U235_0,
    ODE_ATOL,
    ODE_METHOD,
    ODE_RTOL,
    OUTAGE_DAYS,
    P_RATED_TH,
    RATED_FLUX,
    SECONDS_PER_YEAR,
)
from models.pwr import burnup as bm
from models.pwr import efficiency as eff
from models.pwr import materials as mat
from models.pwr.refueling import (
    OUTAGE_DAYS_S,
    T_PHASE2_END_S,
    T_PHASE3_END_S,
    apply_fuel_replacement,
    outage_power_fraction,
)
from models.pwr.samarium import samarium_equilibrium
from models.pwr.xenon import xenon_equilibrium


# ---------------------------------------------------------------------------
# ODE right-hand sides
# ---------------------------------------------------------------------------

def _long_rhs(
    _t: float,
    y: np.ndarray,
    power_frac: float,
    enable_materials: bool,
    t_sg_yr_start: float = 0.0,
    enable_fouling: bool = False,
) -> np.ndarray:
    """
    Long-scale PWR ODE: burnup + nuclide tracking ± material aging. Eqs I.2.1a-c, I.4.2a

    Args:
        _t:               local time within segment [s]
        y:                long-scale state vector, length 5
        power_frac:       power as fraction of rated [dimensionless]
        enable_materials: if True, η_SG decays and fluence accumulates (Phase 3+)
        t_sg_yr_start:    time since last SG replacement at start of this segment [yr]
        enable_fouling:   if True, apply fast-fouling component to k_SG (Eq I.4.2a extension)

    Returns:
        dy/dt: length-5 derivative vector
    """
    P_th = P_RATED_TH * power_frac
    phi = RATED_FLUX * power_frac

    dy = np.zeros(LONG_STATE_LEN)
    dy[LONG_IDX_BU] = bm.burnup_rate(P_th)                                    # Eq I.2.1a
    dy[LONG_IDX_N_U235] = bm.u235_depletion_rate(y[LONG_IDX_N_U235], phi)    # Eq I.2.1b
    dy[LONG_IDX_N_PU239] = bm.pu239_buildup_rate(y[LONG_IDX_N_PU239], phi)   # Eq I.2.1c
    if enable_materials:
        if enable_fouling:
            # k_eff(t_sg) = K_SG_DECAY + K_SG_FOULING × exp(−t_sg / tau)  Eq I.4.2a extension
            t_sg_yr = t_sg_yr_start + _t / SECONDS_PER_YEAR
            k_eff = K_SG_DECAY_PER_S + K_SG_FOULING_PER_S * np.exp(
                -t_sg_yr / K_SG_FOULING_TAU_YR
            )
        else:
            k_eff = K_SG_DECAY_PER_S                                           # Eq I.4.2a
        dy[LONG_IDX_ETA_SG] = -k_eff * y[LONG_IDX_ETA_SG]
        dy[LONG_IDX_FLUENCE] = mat.rpv_fluence_rate(phi)                       # Eq I.4.1a
    # else: fluence and eta_SG frozen at zero derivative (already from np.zeros)
    return dy


def _long_rhs_ramp(
    _t_local: float,
    y: np.ndarray,
    enable_materials: bool,
    t_sg_yr_start: float = 0.0,
    enable_fouling: bool = False,
) -> np.ndarray:
    """
    Long-scale ODE RHS during power-ascension ramp (Phase 4 of outage). Eq I.3.4

    t_local = 0 at start of Phase 4 (end of physics-test phase).
    Power rises from RAMP_START_FRAC at RAMP_RATE until it reaches 1.0.

    Args:
        _t_local:         local time from start of Phase 4 [s]
        y:                long-scale state vector
        enable_materials: if True, η_SG evolves
        t_sg_yr_start:    time since last SG replacement at ramp start [yr]
        enable_fouling:   if True, apply fast-fouling component to k_SG

    Returns:
        dy/dt: length-5 derivative vector
    """
    from config import RAMP_RATE
    from models.pwr.refueling import RAMP_START_FRAC
    power_frac = min(1.0, RAMP_START_FRAC + RAMP_RATE * _t_local)
    return _long_rhs(_t_local, y, power_frac, enable_materials, t_sg_yr_start, enable_fouling)


def _long_rhs_coastdown(
    _t_local: float,
    y: np.ndarray,
    coastdown_dur_s: float,
    p_start: float,
    p_end: float,
    enable_materials: bool,
    t_sg_yr_start: float = 0.0,
    enable_fouling: bool = False,
) -> np.ndarray:
    """
    Long-scale ODE RHS during EOC power coastdown. Eq I.2.4 extension (ENABLE_EOC_COASTDOWN).

    Power tapers linearly from p_start at t_local=0 to p_end at t_local=coastdown_dur_s,
    capturing the gradual power reduction as critical boron approaches zero near EOC.

    Args:
        _t_local:         local time from start of coastdown segment [s]
        y:                long-scale state vector
        coastdown_dur_s:  total duration of the coastdown segment [s]
        p_start:          power fraction at start of coastdown [dimensionless]
        p_end:            power fraction at EOC [dimensionless]
        enable_materials: if True, η_SG evolves
        t_sg_yr_start:    time since last SG replacement at segment start [yr]
        enable_fouling:   if True, apply fast-fouling component to k_SG

    Returns:
        dy/dt: length-5 derivative vector
    """
    if coastdown_dur_s > 0.0:
        frac = min(1.0, _t_local / coastdown_dur_s)
    else:
        frac = 1.0
    power_frac = p_start + frac * (p_end - p_start)
    return _long_rhs(_t_local, y, power_frac, enable_materials, t_sg_yr_start, enable_fouling)


# ---------------------------------------------------------------------------
# Helper: run one constant-power ODE segment
# ---------------------------------------------------------------------------

def _integrate_segment(
    y0: np.ndarray,
    duration_s: float,
    power_frac: float,
    enable_materials: bool,
    pts_per_day: float,
    label: str,
    use_ramp: bool = False,
    t_sg_yr_start: float = 0.0,
    enable_fouling: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Integrate the long-scale ODE over one constant-power segment.

    Returns:
        t_arr:  time array (local, starts at 0) [s]
        y_arr:  state array shape (5, n_pts)
    """
    n_pts = max(2, int(duration_s / 86400.0 * pts_per_day) + 1)
    t_eval = np.linspace(0.0, duration_s, n_pts)

    rhs = _long_rhs_ramp if use_ramp else _long_rhs
    if use_ramp:
        args = (enable_materials, t_sg_yr_start, enable_fouling)
    else:
        args = (power_frac, enable_materials, t_sg_yr_start, enable_fouling)

    sol = solve_ivp(
        rhs,
        (0.0, duration_s),
        y0.copy(),
        method=ODE_METHOD,
        rtol=ODE_RTOL,
        atol=ODE_ATOL,
        args=args,
        t_eval=t_eval,
        dense_output=False,
    )
    if not sol.success:
        raise RuntimeError(f"Long-scale ODE failed in segment '{label}': {sol.message}")
    return sol.t, sol.y


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def long_initial_state(
    BU_0: float = 0.0,
    N_U235: float = N_U235_0,
    N_Pu239: float = N_PU239_0,
    eta_SG: float = ETA_SG_INIT,
    fluence_0: float = 0.0,
) -> np.ndarray:
    """
    Build the long-scale initial state vector (length 5).

    Args:
        BU_0:      initial burnup [MWd/tU]  (0 for a fresh core)
        N_U235:    initial U-235 number density [atoms/cm³]
        N_Pu239:   initial Pu-239 number density [atoms/cm³]
        eta_SG:    initial steam-generator efficiency [dimensionless]
        fluence_0: initial RPV neutron fluence [n/cm²]  (0 for a new vessel)

    Returns:
        y0: length-5 initial state vector
    """
    y0 = np.zeros(LONG_STATE_LEN)
    y0[LONG_IDX_BU] = BU_0
    y0[LONG_IDX_N_U235] = N_U235
    y0[LONG_IDX_N_PU239] = N_Pu239
    y0[LONG_IDX_ETA_SG] = eta_SG
    y0[LONG_IDX_FLUENCE] = fluence_0
    return y0


def run_pwr_long(
    n_cycles: int = 1,
    power_fraction: float = 1.0,
    eta_SG_0: float = ETA_SG_INIT,
    enable_materials: bool = False,
    pts_per_day: float = 1.0,
    delta_f_plug: float = DELTA_F_PLUG_DEFAULT,
    sg_replacement_years: list | None = None,
    enable_sg_fouling: bool = False,
    enable_forced_loss: bool = ENABLE_FORCED_LOSS,
    enable_eoc_coastdown: bool = ENABLE_EOC_COASTDOWN,
    enable_boron_nonlinear: bool = ENABLE_BORON_NONLINEAR,
) -> dict:
    """
    Run n_cycles of the PWR 18-month fuel cycle with 30-day refueling outage.

    DAILY/MONTHLY timescale equations: quasi-static kinetics, analytic Xe/Sm equilibria,
    burnup ODE active.  Material aging ODEs active only when enable_materials=True (Phase 3+).

    Boron letdown uses incremental ΔBU = BU − BU_BOC_ref so that B = B_BOC at every BOC
    regardless of the mixing-rule BU reset history.

    Realism flags (each defaults to the config.py value so callers need not pass them):
        enable_forced_loss:    scale operating power by (1−FORCED_LOSS_RATE); target CF ~90–92%
        enable_eoc_coastdown:  taper power over the final EOC_COASTDOWN_START_FRAC fraction of
                               each cycle from full power down to EOC_COASTDOWN_MIN_POWER
        enable_boron_nonlinear: apply BORON_LETDOWN_EQ_SHAPE_EXP + B_EOC_RESIDUAL_PPM to
                               equilibrium-cycle boron letdown

    Args:
        n_cycles:              number of complete fuel cycles to simulate
        power_fraction:        fraction of rated thermal power during normal operation [0, 1]
        eta_SG_0:              initial steam-generator efficiency [dimensionless]
        enable_materials:      activate η_SG aging ODE (Eq I.4.2a) and RPV fluence (Eq I.4.1a)
        pts_per_day:           output time-resolution; 1.0 = daily points, 24.0 = hourly
        delta_f_plug:          SG tube plugging fraction per refueling outage [0, 1] (Eq I.4.2b)
        sg_replacement_years:  list of plant ages [yr] at which to replace the SG (η_SG reset
                               to ETA_SG_REPLACE_FRAC × ETA_SG_INIT = 0.779); None = no replacement
        enable_sg_fouling:     if True, add fast-fouling exponential to k_SG (Eq I.4.2a extension);
                               requires enable_materials=True to have any effect
        enable_forced_loss:    if True, multiply operating power_fraction by (1−FORCED_LOSS_RATE)
        enable_eoc_coastdown:  if True, add linearly-tapered coastdown at end of each cycle
        enable_boron_nonlinear: if True, apply curvature + EOC residual to equilibrium boron letdown

    Returns:
        dict with keys:
            't_days'             [days]       — time since start of first cycle
            'BU'                 [MWd/tU]    — absolute burnup (resets at refueling)
            'delta_BU'           [MWd/tU]    — incremental burnup since last BOC
            'B'                  [ppm]       — dissolved boron (Eq I.2.4)
            'power_frac'         [−]         — power fraction at each output point
            'P_th_MW'            [MW]        — thermal power
            'P_elec_MW'          [MW]        — electrical power (Eq I.2.5b)
            'N_U235'             [atoms/cm³] — U-235 number density
            'N_Pu239'            [atoms/cm³] — Pu-239 number density
            'eta_SG'             [−]         — steam-generator efficiency
            'Xe_eq'              [atoms/cm³] — analytic Xe equilibrium (Eq I.2.2)
            'Sm_eq'              [atoms/cm³] — analytic Sm equilibrium (Eq I.2.3)
            'CF'                 [−]         — capacity factor over total simulated period
            'cycle'              [int]       — cycle number at each output point (1-indexed)
            'fluence'            [n/cm²]     — cumulative RPV beltline neutron fluence
            'delta_DBTT'         [°C]        — DBTT shift (Eq I.4.1b; zero if enable_materials=False)
            't_since_refuel_days'[days]      — operating days since last cladding replacement
            'delta_ox_um'        [μm]        — cladding oxide thickness (Eq I.4.3a)
            'H_pickup_wppm'      [wppm]      — cladding hydrogen pickup (Eq I.4.3b)
            'fc_MPa'             [MPa]       — concrete compressive strength (Eq I.4.4)

    Raises:
        RuntimeError: if any ODE integration segment fails.
        ValueError:   if n_cycles < 1.
    """
    if n_cycles < 1:
        raise ValueError(f"n_cycles must be >= 1, got {n_cycles}")

    # Normalise SG replacement schedule; None → empty list (no replacement)
    _sg_years: list[float] = sorted(sg_replacement_years) if sg_replacement_years else []

    y0 = long_initial_state(eta_SG=eta_SG_0)
    BU_BOC_ref = 0.0   # BU at start of current cycle; used for ΔBU / boron formula

    # Accumulators
    t_all: list[float] = []
    BU_all: list[float] = []
    N_U235_all: list[float] = []
    N_Pu239_all: list[float] = []
    eta_SG_all: list[float] = []
    fluence_all: list[float] = []
    pf_all: list[float] = []
    BU_ref_all: list[float] = []  # BU_BOC_ref at each output point
    cycle_all: list[int] = []

    energy_generated_s = 0.0     # integrated power × time [P_rated · s], for CF
    t_offset = 0.0               # cumulative time offset [s]

    cycle_duration_s = (CYCLE_DAYS * 86400.0 + OUTAGE_DAYS_S)  # 570 days per cycle

    # SG replacement / fouling tracking
    t_sg_current_yr = 0.0        # time since last SG replacement at start of current segment [yr]
    t_prev_cycle_end_yr = 0.0    # plant age at the end of the previous operating phase [yr]

    # Forced-loss: effective operating power fraction (Eq I.5 extension).
    # FORCED_LOSS_RATE models unplanned outages / partial derates distributed
    # across non-outage time.  Applied once here so BU, P_elec, and CF are all
    # consistent.  Only active when enable_forced_loss=True.
    op_power = power_fraction * (1.0 - FORCED_LOSS_RATE) if enable_forced_loss else power_fraction

    # EOC coastdown timing derived from BU_EOC_CALIBRATED (Eq I.2.4 extension).
    # At full operating power the cycle burns BU_EOC_CALIBRATED in CYCLE_DAYS days,
    # so the coastdown start is simply EOC_COASTDOWN_START_FRAC × CYCLE_DAYS.
    coastdown_start_s = EOC_COASTDOWN_START_FRAC * CYCLE_DAYS * 86400.0
    normal_op_dur_s = coastdown_start_s                      # segment A1 duration [s]
    coastdown_dur_s = CYCLE_DAYS * 86400.0 - coastdown_start_s  # segment A2 duration [s]
    # EOC_COASTDOWN_MIN_POWER is an absolute fraction of rated power (e.g. 0.90 = 90 % rated).
    # Clip to op_power so the "coastdown" never increases power (edge case if op_power < 0.90).
    p_coast_end = min(op_power, EOC_COASTDOWN_MIN_POWER)      # absolute floor power [−]

    for cyc in range(1, n_cycles + 1):
        # ----------------------------------------------------------------
        # A.  Operating cycle: CYCLE_DAYS at normal power (optionally split
        #     into a full-power segment + EOC coastdown segment).
        # ----------------------------------------------------------------
        op_pts_per_day = max(pts_per_day, 1.0)

        if enable_eoc_coastdown:
            # A1 — full-power (or forced-loss-derated) segment up to coastdown start
            t_op, y_op = _integrate_segment(
                y0,
                normal_op_dur_s,
                op_power,
                enable_materials,
                op_pts_per_day,
                label=f"cycle {cyc} operation (pre-coastdown)",
                t_sg_yr_start=t_sg_current_yr,
                enable_fouling=enable_sg_fouling,
            )
            _append(t_all, BU_all, N_U235_all, N_Pu239_all, eta_SG_all, fluence_all,
                    pf_all, BU_ref_all, cycle_all,
                    t_op, y_op, np.full(len(t_op), op_power), BU_BOC_ref, t_offset, cyc)
            energy_generated_s += op_power * normal_op_dur_s
            t_offset += normal_op_dur_s
            t_sg_current_yr += normal_op_dur_s / SECONDS_PER_YEAR
            y_pre_coast = y_op[:, -1].copy()

            # A2 — EOC coastdown: power tapers linearly from op_power to p_coast_end
            coastdown_pts_per_day = max(op_pts_per_day, 4.0)  # fine enough to resolve taper
            n_coast = max(2, int(coastdown_dur_s / 86400.0 * coastdown_pts_per_day) + 1)
            t_eval_coast = np.linspace(0.0, coastdown_dur_s, n_coast)

            sol_coast = solve_ivp(
                _long_rhs_coastdown,
                (0.0, coastdown_dur_s),
                y_pre_coast.copy(),
                method=ODE_METHOD,
                rtol=ODE_RTOL,
                atol=ODE_ATOL,
                args=(coastdown_dur_s, op_power, p_coast_end,
                      enable_materials, t_sg_current_yr, enable_sg_fouling),
                t_eval=t_eval_coast,
                dense_output=False,
            )
            if not sol_coast.success:
                raise RuntimeError(
                    f"Long-scale ODE failed in 'cycle {cyc} EOC coastdown': {sol_coast.message}"
                )
            # Reconstruct time-varying power fraction for output arrays
            pf_coast = op_power + (p_coast_end - op_power) * np.minimum(
                1.0, sol_coast.t / coastdown_dur_s
            )
            _append(t_all, BU_all, N_U235_all, N_Pu239_all, eta_SG_all, fluence_all,
                    pf_all, BU_ref_all, cycle_all,
                    sol_coast.t, sol_coast.y, pf_coast, BU_BOC_ref, t_offset, cyc)
            # Energy: integral of linear ramp from op_power to p_coast_end over coastdown_dur_s
            energy_generated_s += 0.5 * (op_power + p_coast_end) * coastdown_dur_s
            t_offset += coastdown_dur_s
            t_sg_current_yr += coastdown_dur_s / SECONDS_PER_YEAR
            y_EOC = sol_coast.y[:, -1].copy()

        else:
            # Standard path: constant op_power for the full CYCLE_DAYS
            t_op, y_op = _integrate_segment(
                y0,
                CYCLE_DAYS * 86400.0,
                op_power,
                enable_materials,
                op_pts_per_day,
                label=f"cycle {cyc} operation",
                t_sg_yr_start=t_sg_current_yr,
                enable_fouling=enable_sg_fouling,
            )
            _append(t_all, BU_all, N_U235_all, N_Pu239_all, eta_SG_all, fluence_all,
                    pf_all, BU_ref_all, cycle_all,
                    t_op, y_op, np.full(len(t_op), op_power), BU_BOC_ref, t_offset, cyc)

            energy_generated_s += op_power * CYCLE_DAYS * 86400.0
            t_offset += CYCLE_DAYS * 86400.0
            y_EOC = y_op[:, -1].copy()
            t_sg_current_yr += CYCLE_DAYS * 86400.0 / SECONDS_PER_YEAR

        t_cycle_end_yr = t_offset / SECONDS_PER_YEAR

        # ----------------------------------------------------------------
        # SG replacement check: apply at the start of the outage if this
        # cycle's end crosses a scheduled replacement year.  Eq I.4.2 note.
        # ----------------------------------------------------------------
        if enable_materials:
            for replace_yr in _sg_years:
                if t_prev_cycle_end_yr < replace_yr <= t_cycle_end_yr:
                    y_EOC[LONG_IDX_ETA_SG] = ETA_SG_INIT * ETA_SG_REPLACE_FRAC
                    t_sg_current_yr = 0.0   # reset fouling clock for new SG
                    break
        t_prev_cycle_end_yr = t_cycle_end_yr

        # ----------------------------------------------------------------
        # B.  Outage Phases 1-2: P=0 (days 0-22 of outage)
        # ----------------------------------------------------------------
        t_pre, y_pre = _integrate_segment(
            y_EOC,
            T_PHASE2_END_S,
            0.0,
            enable_materials,
            max(pts_per_day, 1.0),
            label=f"cycle {cyc} outage phases 1-2",
            t_sg_yr_start=t_sg_current_yr,
            enable_fouling=enable_sg_fouling,
        )
        _append(t_all, BU_all, N_U235_all, N_Pu239_all, eta_SG_all, fluence_all,
                pf_all, BU_ref_all, cycle_all,
                t_pre, y_pre, np.zeros(len(t_pre)), BU_BOC_ref, t_offset, cyc)

        # Energy from P=0 phases is zero; skip
        t_offset += T_PHASE2_END_S
        t_sg_current_yr += T_PHASE2_END_S / SECONDS_PER_YEAR
        y_pre_reset = y_pre[:, -1].copy()

        # ----------------------------------------------------------------
        # C.  Apply fuel replacement reset rules at end of Phase 2
        #     (day 22 of outage).  Eqs I.3.3a-c.
        # ----------------------------------------------------------------
        sm_eq = samarium_equilibrium()  # flux-independent; used in Sm reset
        reset = apply_fuel_replacement(
            BU_at_outage=y_pre_reset[LONG_IDX_BU],
            Sm_eq_prev=sm_eq,
            N_Pu239_at_outage=y_pre_reset[LONG_IDX_N_PU239],
        )
        y_post = y_pre_reset.copy()
        y_post[LONG_IDX_BU] = reset['BU']
        y_post[LONG_IDX_N_PU239] = reset['N_Pu239']
        BU_BOC_ref = reset['BU']  # new BOC reference for boron letdown next cycle

        # Eq I.4.2b: apply η_SG tube-plugging update at each refueling outage
        if enable_materials:
            y_post[LONG_IDX_ETA_SG] = mat.eta_sg_refueling_update(
                y_post[LONG_IDX_ETA_SG], delta_f_plug
            )

        # ----------------------------------------------------------------
        # D.  Outage Phase 3: low-power physics tests (days 22-24)
        # ----------------------------------------------------------------
        # Fuel was replaced at day 22 — the plant is now on the *incoming*
        # cycle. Tag phase 3/4 with next_cyc so boron uses that cycle's B_BOC
        # (Eq I.2.4 + first-core extension). Tagging the outgoing cycle here
        # wrongly spiked boron to the previous B_BOC, then snapped down when
        # the next operating cycle began.
        next_cyc = cyc + 1
        phase3_dur = T_PHASE3_END_S - T_PHASE2_END_S  # 2 days
        phase3_pts = max(pts_per_day, 1.0)
        t_p3, y_p3 = _integrate_segment(
            y_post,
            phase3_dur,
            0.025,
            enable_materials,
            phase3_pts,
            label=f"cycle {cyc}→{next_cyc} outage phase 3",
            t_sg_yr_start=t_sg_current_yr,
            enable_fouling=enable_sg_fouling,
        )
        _append(t_all, BU_all, N_U235_all, N_Pu239_all, eta_SG_all, fluence_all,
                pf_all, BU_ref_all, cycle_all,
                t_p3, y_p3, np.full(len(t_p3), 0.025), BU_BOC_ref, t_offset, next_cyc)

        energy_generated_s += 0.025 * phase3_dur
        t_offset += phase3_dur
        t_sg_current_yr += phase3_dur / SECONDS_PER_YEAR
        y_p3_end = y_p3[:, -1].copy()

        # ----------------------------------------------------------------
        # E.  Outage Phase 4: power-ascension ramp (days 24-30). Eq I.3.4
        #     Higher time resolution (hourly) to resolve the ramp profile.
        # ----------------------------------------------------------------
        ramp_dur = OUTAGE_DAYS_S - T_PHASE3_END_S   # 6 days
        ramp_pts_per_day = max(pts_per_day, 24.0)   # at least hourly during ramp
        t_ramp, y_ramp = _integrate_segment(
            y_p3_end,
            ramp_dur,
            0.0,                   # ignored — _long_rhs_ramp computes power internally
            enable_materials,
            ramp_pts_per_day,
            label=f"cycle {cyc}→{next_cyc} power ascension",
            use_ramp=True,
            t_sg_yr_start=t_sg_current_yr,
            enable_fouling=enable_sg_fouling,
        )

        from config import RAMP_RATE
        from models.pwr.refueling import RAMP_START_FRAC
        ramp_pf = np.minimum(1.0, RAMP_START_FRAC + RAMP_RATE * t_ramp)
        _append(t_all, BU_all, N_U235_all, N_Pu239_all, eta_SG_all, fluence_all,
                pf_all, BU_ref_all, cycle_all,
                t_ramp, y_ramp, ramp_pf, BU_BOC_ref, t_offset, next_cyc)

        # Energy from ramp: integral of min(1, 0.025 + RAMP_RATE * t) dt over ramp_dur
        # Computed analytically: split at t_full where power reaches 1.0
        t_full = (1.0 - RAMP_START_FRAC) / RAMP_RATE
        if t_full <= ramp_dur:
            e_ramp = (RAMP_START_FRAC * t_full + 0.5 * RAMP_RATE * t_full ** 2
                      + 1.0 * (ramp_dur - t_full))
        else:
            e_ramp = RAMP_START_FRAC * ramp_dur + 0.5 * RAMP_RATE * ramp_dur ** 2
        energy_generated_s += e_ramp

        t_offset += ramp_dur
        t_sg_current_yr += ramp_dur / SECONDS_PER_YEAR
        y0 = y_ramp[:, -1].copy()  # carry over into next cycle

    # ----------------------------------------------------------------
    # Build output arrays
    # ----------------------------------------------------------------
    t_s = np.array(t_all, dtype=float)
    BU_arr = np.array(BU_all, dtype=float)
    N_U235_arr = np.array(N_U235_all, dtype=float)
    N_Pu239_arr = np.array(N_Pu239_all, dtype=float)
    eta_SG_arr = np.array(eta_SG_all, dtype=float)
    fluence_arr = np.array(fluence_all, dtype=float)
    pf_arr = np.array(pf_all, dtype=float)
    BU_ref_arr = np.array(BU_ref_all, dtype=float)
    cycle_arr = np.array(cycle_all, dtype=int)

    delta_BU = BU_arr - BU_ref_arr
    # Per-cycle boron letdown: Cycle 1 uses B_BOC_FIRST_CORE + concave shape;
    # later cycles converge to equilibrium. Eqs I.2.4 + first-core extension.
    # With enable_boron_nonlinear: equilibrium cycles also get slight curvature and
    # a nonzero EOC residual (Eq I.2.4 extension, ENABLE_BORON_NONLINEAR).
    _b_residual = B_EOC_RESIDUAL_PPM if enable_boron_nonlinear else 0.0
    B_arr = np.array([
        bm.boron_letdown(
            float(dbu),
            B_boc=bm.boron_boc_for_cycle(int(c)),
            shape_exp=(
                BORON_LETDOWN_EQ_SHAPE_EXP
                if (enable_boron_nonlinear and int(c) >= EQUIL_CYCLE_ONSET)
                else bm.letdown_shape_for_cycle(int(c))
            ),
            residual_ppm=_b_residual,
        )
        for dbu, c in zip(delta_BU, cycle_arr)
    ])
    P_th_arr = P_RATED_TH * pf_arr
    P_elec_arr = np.array([eff.electrical_power(p, e) for p, e in zip(P_th_arr, eta_SG_arr)])

    phi_arr = RATED_FLUX * pf_arr
    Xe_eq_arr = np.where(phi_arr > 0, xenon_equilibrium(phi_arr), 0.0)
    Sm_eq_val = samarium_equilibrium()  # flux-independent
    Sm_eq_arr = np.where(phi_arr > 0, Sm_eq_val, 0.0)

    total_duration_s = float(n_cycles) * cycle_duration_s
    CF = energy_generated_s / total_duration_s

    # ----------------------------------------------------------------
    # Phase 3: material aging derived quantities
    # ----------------------------------------------------------------
    t_days_arr = t_s / 86400.0

    # ΔDBTT from RPV fluence (Eq I.4.1b)
    delta_DBTT_arr = np.vectorize(mat.dbtt_shift)(fluence_arr)

    # Cladding oxidation: time since last fuel replacement resets at each BOC.
    # Each cycle's operating phase starts at t = (cyc-1)×(CYCLE_DAYS+OUTAGE_DAYS).
    # t_since_refuel is clipped to CYCLE_DAYS so outage days don't add exposure.
    cycle_total_days = float(CYCLE_DAYS + OUTAGE_DAYS)
    t_cycle_start_days = (cycle_arr - 1).astype(float) * cycle_total_days
    t_since_refuel_days = np.clip(t_days_arr - t_cycle_start_days, 0.0, float(CYCLE_DAYS))

    delta_ox_arr = np.vectorize(mat.cladding_oxidation)(t_since_refuel_days)
    H_pickup_arr = F_H * delta_ox_arr

    # Concrete compressive strength (Eq I.4.4) — uses RPV fluence as proxy
    fc_arr = np.vectorize(mat.concrete_strength)(fluence_arr)

    return {
        't_days': t_days_arr,
        'BU': BU_arr,
        'delta_BU': delta_BU,
        'B': B_arr,
        'power_frac': pf_arr,
        'P_th_MW': P_th_arr / 1e6,
        'P_elec_MW': P_elec_arr / 1e6,
        'N_U235': N_U235_arr,
        'N_Pu239': N_Pu239_arr,
        'eta_SG': eta_SG_arr,
        'Xe_eq': Xe_eq_arr,
        'Sm_eq': Sm_eq_arr,
        'CF': CF,
        'cycle': cycle_arr,
        # Phase 3 material aging outputs
        'fluence': fluence_arr,
        'delta_DBTT': delta_DBTT_arr,
        't_since_refuel_days': t_since_refuel_days,
        'delta_ox_um': delta_ox_arr,
        'H_pickup_wppm': H_pickup_arr,
        'fc_MPa': fc_arr,
    }


# ---------------------------------------------------------------------------
# Phase 4: event-injected long-scale run
# ---------------------------------------------------------------------------

def run_pwr_long_with_events(
    scheduler: "EventScheduler",
    n_cycles: int = 1,
    power_fraction: float = 1.0,
    eta_SG_0: float = ETA_SG_INIT,
    enable_materials: bool = False,
    pts_per_day: float = 1.0,
    delta_f_plug: float = DELTA_F_PLUG_DEFAULT,
    sg_replacement_years: list | None = None,
    enable_sg_fouling: bool = False,
) -> dict:
    """
    Run long-scale PWR simulation with user events applied. Phase 4.

    Executes the baseline via run_pwr_long, then post-processes the output
    arrays to reflect active scheduler events at each time point:

      FLOW_RATE        -> mdot_frac applied per Eq I.2.5c; P_elec recalculated
      LOAD_FOLLOW      -> power_setpoint applied as ceiling on power_frac
      UNPLANNED_OUTAGE -> power_setpoint=0 forces power to zero during outage

    APPROXIMATION: burnup/nuclide ODEs ran at the baseline power level.
    Event-modulated power affects power_frac, P_th_MW, P_elec_MW, and CF
    output arrays only.  Full re-integration at event-modulated power is
    deferred to Phase 5 (timescale zoom integration).

    Args:
        scheduler:        EventScheduler with user-scheduled events
        n_cycles:         number of fuel cycles
        power_fraction:   baseline power as fraction of rated [0, 1]
        eta_SG_0:         initial steam-generator efficiency
        enable_materials: activate aging ODEs (Phase 3+)
        pts_per_day:      output time resolution
        delta_f_plug:     SG tube plugging fraction per outage

    Returns:
        dict identical to run_pwr_long output, plus:
            'mdot_frac'      [dimensionless] — flow fraction at each output point
            'power_setpoint' [dimensionless] — scheduler setpoint at each output point

    Raises:
        RuntimeError: if any ODE segment fails
        ValueError:   if n_cycles < 1
    """
    result = run_pwr_long(
        n_cycles=n_cycles,
        power_fraction=power_fraction,
        eta_SG_0=eta_SG_0,
        enable_materials=enable_materials,
        pts_per_day=pts_per_day,
        delta_f_plug=delta_f_plug,
        sg_replacement_years=sg_replacement_years,
        enable_sg_fouling=enable_sg_fouling,
    )

    t_years = result['t_days'] / 365.25

    # Resolve scheduler parameters at every output point
    mdot_frac_arr = np.array(
        [float(scheduler.get_param('mdot_frac', float(t), 1.0)) for t in t_years]
    )
    power_set_arr = np.array(
        [float(scheduler.get_param('power_setpoint', float(t), 1.0)) for t in t_years]
    )

    # Effective power: event setpoint is a ceiling, not a floor.
    # This prevents LOAD_FOLLOW from overriding the refueling outage (power=0).
    effective_pf = np.minimum(power_set_arr, result['power_frac'])

    # Recalculate P_th and P_elec with event-modified power and flow
    P_th_adj_W = P_RATED_TH * effective_pf
    P_elec_adj_MW = np.array([
        eff.electrical_power(float(p), float(e), float(m)) / 1e6
        for p, e, m in zip(P_th_adj_W, result['eta_SG'], mdot_frac_arr)
    ])

    # Recompute capacity factor as time-average of effective power fraction
    t_s = result['t_days'] * 86400.0
    if len(t_s) > 1:
        cf_adj = float(np.trapezoid(effective_pf, t_s) / (t_s[-1] - t_s[0]))
    else:
        cf_adj = float(effective_pf[0]) if len(effective_pf) else result['CF']

    out = dict(result)
    out['power_frac'] = effective_pf
    out['P_th_MW'] = P_th_adj_W / 1e6
    out['P_elec_MW'] = P_elec_adj_MW
    out['CF'] = cf_adj
    out['mdot_frac'] = mdot_frac_arr
    out['power_setpoint'] = power_set_arr
    return out


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _append(
    t_all, BU_all, N_U235_all, N_Pu239_all, eta_SG_all, fluence_all,
    pf_all, BU_ref_all, cycle_all,
    t_seg: np.ndarray,
    y_seg: np.ndarray,
    pf_seg: np.ndarray,
    BU_ref: float,
    t_offset: float,
    cyc: int,
) -> None:
    """Append one ODE segment's output into the accumulator lists."""
    t_all.extend((t_seg + t_offset).tolist())
    BU_all.extend(y_seg[LONG_IDX_BU].tolist())
    N_U235_all.extend(y_seg[LONG_IDX_N_U235].tolist())
    N_Pu239_all.extend(y_seg[LONG_IDX_N_PU239].tolist())
    eta_SG_all.extend(y_seg[LONG_IDX_ETA_SG].tolist())
    fluence_all.extend(y_seg[LONG_IDX_FLUENCE].tolist())
    pf_all.extend(pf_seg.tolist())
    BU_ref_all.extend([BU_ref] * len(t_seg))
    cycle_all.extend([cyc] * len(t_seg))


