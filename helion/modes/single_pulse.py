# helion/modes/single_pulse.py — Single FRC pulse mode orchestrator. 3E.3
# Assembles helion/physics/ models and helion/core/pulse_solver into one callable.
# Equivalent to what ui/transient.py does for the PWR: builds inputs, runs solver, returns results.
# Spec refs: Eqs II.1.2–II.1.4 (one complete compress → burn → expand cycle).

from __future__ import annotations

import math
from typing import Any

import numpy as np

from helion.config import (
    E_DHE3_J,
    E_DD_TP_J,
    E_DD_HE3N_J,
    E_DT_J,
    HELION_N_REF_CM3,
    HELION_P_HEAT_W,
    HELION_T_PRE_KEV,
    HELION_TAU_E_S,
    HELION_VOLUME_CM3,
    HELION_Z_EFF_0,
    K_BETA,
    KEV_TO_J,
)
from helion.core.pulse_solver import (
    IDX_E_ELEC,
    IDX_E_HEAT,
    IDX_N_D,
    IDX_N_HE3,
    IDX_N_N,
    IDX_N_T,
    IDX_V,
    IDX_W,
    B_drive_func,
    build_initial_state,
    run_pulse,
)
from helion.physics.compression import compression_ratio_from_temperatures
from helion.physics.energy_balance import merge_efficiency
from helion.physics.losses import p_bremsstrahlung
from helion.physics.reactivity import (
    bosch_hale_sigma_v,
    bosch_hale_sigma_v_dd_tp,
    bosch_hale_sigma_v_dd_he3n,
    bosch_hale_sigma_v_dt,
    dd_branching_tp,
)


def build_params(
    T_pre_keV: float,
    T_post_keV: float,
    hold_ms: float,
    offset_ms: float,
    fill: float,
    eta_direct: float,
    P_heat_W: float,
    tau_E_s: float,
    Z_eff: float,
    volume_cm3: float,
) -> dict:
    """
    Build the params dict for B_drive_func and derivatives from UI slider values.

    Timing layout:
      [0, t_merge_s):                formation settling (plasma cold at T_form)
      [t_merge_s center]:            smooth merge Gaussian deposits E_merge_J
      [t_comp_start_s, t_comp_end_s): tanh B ramp (compression)
      [t_comp_end_s, t_burn_end_s):  B at peak, burn + auxiliary heating
      [t_burn_end_s, t_end_s):       tanh B ramp (expansion, DEC recovery)

    Magnet strength → ε = (T_post/T_pre)^1.5 → B_peak = B_guide · ε
    Pulse speed     → comp_duration = 5 ms × (T_pre_ref/T_pre)  (faster T_pre → shorter ramp)
    Pulse offset    → t_comp_start_s = offset_ms × 1e-3 (asymmetric end timing)

    Args:
        T_pre_keV:   pre-compression ion temperature [keV]
        T_post_keV:  target burn temperature [keV]
        hold_ms:     active burn window [ms]
        offset_ms:   timing offset before compression start [ms]
        fill:        fill density factor [dimensionless]
        eta_direct:  direct energy conversion efficiency [dimensionless] (user-supplied, A11)
        P_heat_W:    auxiliary heating during burn [W]
        tau_E_s:     confinement time [s]
        Z_eff:       effective charge [dimensionless]
        volume_cm3:  plasma volume [cm³]

    Returns:
        params dict accepted by B_drive_func and _frc_rhs
    """
    # Compression ratio (Eq II.1.4a: ε = (T_post/T_pre)^(3/2))
    eps = compression_ratio_from_temperatures(T_pre_keV, T_post_keV)

    # B_guide = 1 T (normalised reference); B_peak = B_guide × ε
    # This ensures T_peak = T_pre × ε^(2/3) = T_post after adiabatic compression
    # (derived from dW/dt = (2W/3B)·dB/dt with V·B = const → W ∝ B^(2/3) → T ∝ B^(2/3))
    B_guide = 1.0
    B_peak = B_guide * eps

    # Timing: compression ramp scales with pulse speed (T_pre proxy)
    comp_dur_s = 5e-3 * (HELION_T_PRE_KEV / max(T_pre_keV, 0.1))   # [s]
    t_merge_s = max(comp_dur_s * 0.4, 1e-3)                          # merge centre [s]
    sig_merge_s = max(comp_dur_s * 0.08, 0.3e-3)                     # Gaussian σ [s]

    t_comp_start_s = t_merge_s + 3.0 * sig_merge_s + offset_ms * 1e-3
    t_comp_end_s = t_comp_start_s + comp_dur_s
    t_burn_end_s = t_comp_end_s + hold_ms * 1e-3
    t_end_s = t_burn_end_s + comp_dur_s

    # Initial particle counts and merge energy
    n_pre = fill * HELION_N_REF_CM3
    N_D_0 = 0.5 * n_pre * volume_cm3
    N_He3_0 = 0.5 * n_pre * volume_cm3
    N_tot_0 = N_D_0 + N_He3_0

    T_form_keV = 0.05 * T_pre_keV
    W_form = 1.5 * N_tot_0 * T_form_keV * KEV_TO_J
    W_pre_target = 1.5 * N_tot_0 * T_pre_keV * KEV_TO_J

    # merge_efficiency from 3D.4 (reuse — no duplication)
    eta_m, _, _ = merge_efficiency(T_pre_keV, T_post_keV, offset_ms)
    E_merge_J = eta_m * max(W_pre_target - W_form, 0.0)

    return {
        # Magnet drive (3E.1)
        "B_guide_T": B_guide,
        "B_peak_T": B_peak,
        "t_comp_start_s": t_comp_start_s,
        "t_comp_end_s": t_comp_end_s,
        "t_burn_end_s": t_burn_end_s,
        "t_end_s": t_end_s,
        # Merge (3E.5)
        "t_merge_s": t_merge_s,
        "sigma_merge_s": sig_merge_s,
        "E_merge_J": E_merge_J,
        # Plasma physics
        "tau_E_s": tau_E_s,
        "Z_eff": Z_eff,
        "P_heat_W": P_heat_W,
        "eta_direct": eta_direct,
        "V_0_cm3": volume_cm3,
        # Reference values for KPI post-processing
        "T_pre_keV": T_pre_keV,
        "T_post_keV": T_post_keV,
        "fill": fill,
        "n_pre": n_pre,
        "eps": eps,
    }


def _trajectory_kpis(sol: Any, params: dict) -> dict[str, float]:
    """
    Compute all Single Pulse KPIs from the ODE trajectory. 3E.3

    Extracts peak and aggregate values to replace static 3B/3C/3D table.

    Returns dict matching SINGLE_PULSE_KPIS keys.
    """
    t = sol.t
    y = sol.y

    W_arr = y[IDX_W]
    N_D_arr = y[IDX_N_D]
    N_He3_arr = y[IDX_N_HE3]
    V_arr = y[IDX_V]
    E_heat_final = float(y[IDX_E_HEAT, -1])
    E_elec_final = float(y[IDX_E_ELEC, -1])
    N_T_final = float(y[IDX_N_T, -1])
    N_n_final = float(y[IDX_N_N, -1])

    N_D_arr_safe = np.maximum(N_D_arr, 0.0)
    N_He3_arr_safe = np.maximum(N_He3_arr, 0.0)
    N_T_arr_kpi = np.maximum(y[IDX_N_T], 0.0)   # tritium count trajectory [atoms]
    V_arr_safe = np.maximum(V_arr, params["V_0_cm3"] * 1e-4)

    # Temperature and density trajectories
    N_tot_arr = np.maximum(N_D_arr_safe + N_He3_arr_safe, 1.0)
    T_keV_arr = np.maximum(W_arr, 0.0) / (1.5 * N_tot_arr * KEV_TO_J)
    n_i_arr = N_tot_arr / V_arr_safe

    T_peak = float(np.max(T_keV_arr))
    n_peak = float(np.max(n_i_arr))

    # Fusion power trajectory [W] — includes D-T secondary burn
    P_fus_arr = np.zeros(len(t))
    for i, (Ti, Vi) in enumerate(zip(T_keV_arr, V_arr_safe)):
        if Ti >= 0.5:
            nd = N_D_arr_safe[i] / Vi
            nh = N_He3_arr_safe[i] / Vi
            n_t = N_T_arr_kpi[i] / Vi

            sv_DD_tp = bosch_hale_sigma_v_dd_tp(Ti)
            sv_DD_he3n = bosch_hale_sigma_v_dd_he3n(Ti)
            f_tp = dd_branching_tp(Ti)
            R_DD_total = 0.5 * nd ** 2 * (sv_DD_tp + sv_DD_he3n) * Vi
            R_DD_tp = R_DD_total * f_tp
            R_DD_he3n = R_DD_total * (1.0 - f_tp)

            R_DHe3 = nd * nh * bosch_hale_sigma_v(Ti) * Vi
            R_DT = nd * n_t * bosch_hale_sigma_v_dt(Ti) * Vi

            P_fus_arr[i] = (
                R_DHe3 * E_DHE3_J
                + R_DD_tp * E_DD_TP_J
                + R_DD_he3n * E_DD_HE3N_J
                + R_DT * E_DT_J  # total DT energy (Q_sci uses total fusion, incl. neutron)
            )

    # Energy accounting
    E_fus_total = float(np.trapezoid(P_fus_arr, t))   # [J], total fusion energy

    # Q_sci  = total fusion energy / total input energy (pure physics gain).
    # Q_wall = TRAJECTORY wall-plug gain. E_elec_final is integrated from the ODE
    #   (IDX_E_ELEC) and accrues ONLY from expansion-phase DEC recovery, not from
    #   all of P_fus. This is the conservative counterpart to the idealized
    #   energy.engineering_gain() (Eqs II.2.4b-c). Both equal −1 at η_direct = 0.
    #   See CLAUDE.md audit finding 7 / energy.py module header.
    Q_sci = E_fus_total / E_heat_final if E_heat_final > 0.0 else float("nan")
    Q_wall = (E_elec_final - E_heat_final) / E_heat_final if E_heat_final > 0.0 else float("nan")

    # β=1 peak field required at peak conditions
    V_min_idx = int(np.argmin(V_arr_safe))
    V_min_cm3 = float(V_arr_safe[V_min_idx])
    n_at_peak_B = N_tot_arr[V_min_idx] / V_arr_safe[V_min_idx]
    T_at_peak_B = T_keV_arr[V_min_idx]
    B_at_beta1 = math.sqrt(K_BETA * n_at_peak_B * 2.0 * T_at_peak_B) if T_at_peak_B > 0.0 else 0.0

    # Peak β at V_min (peak compression): consistent with B_at_beta1 and B-field plot scale.
    # β = (B_β=1 / B_max)² using the same n, T as B_at_beta1 — not mixed n_peak/T_peak maxima.
    from helion.config import HELION_B_MAX_T
    from helion.physics.compression import beta_from_required_field, ideal_adiabatic_peak_conditions
    beta_val = beta_from_required_field(B_at_beta1, HELION_B_MAX_T)
    _ideal = ideal_adiabatic_peak_conditions(
        params["T_pre_keV"], params["T_post_keV"], params["fill"],
    )

    # Scenario-dependent FRC τ_E from Bohm-type scaling; hard-capped at hold duration.
    # APPROXIMATION: beyond Spec A7 — actual FRC confinement not modelled.
    from helion.physics.losses import frc_tau_e_eff
    hold_s = params["t_burn_end_s"] - params["t_comp_end_s"]
    tau_E_scaling, tau_E_eff = frc_tau_e_eff(B_at_beta1, V_min_cm3, T_at_peak_B, hold_s)

    # Triple product at peak using scenario-specific τ_E_eff
    triple = n_peak * T_peak * tau_E_eff

    # Burnup fraction: ΔN_He3 / N_He3_initial
    N_He3_init = float(y[IDX_N_HE3, 0])
    N_He3_final = float(y[IDX_N_HE3, -1])
    f_burn = max(N_He3_init - N_He3_final, 0.0) / max(N_He3_init, 1.0)

    # Merge efficiency and Pfus/Pbrem from 3D.4 and 3C.3 (reuse, no duplication)
    from helion.physics.energy_balance import merge_efficiency, pfus_pbrem_ratio
    eta_merge, eta_speed, eta_offset = merge_efficiency(
        params["T_pre_keV"], params["T_post_keV"], 0.0  # offset already encoded in E_merge
    )

    ratio_fb = pfus_pbrem_ratio(n_peak, T_peak, params["Z_eff"]) if n_peak > 0.0 else 0.0

    return {
        "T_peak_keV": T_peak,
        "n_peak_cm3": n_peak,
        "B_at_beta1_T": B_at_beta1,
        "beta_val": beta_val,
        "beta_ideal": _ideal["beta_at_Bmax"],
        "T_at_Vmin_keV": T_at_peak_B,
        "n_at_Vmin_cm3": n_at_peak_B,
        "tau_E_scaling_s": tau_E_scaling,
        "tau_E_eff_s": tau_E_eff,
        "triple_product": triple,
        "f_burn": f_burn,
        "Q_sci": Q_sci,
        "Q_wall": Q_wall,
        "eta_merge": eta_merge,
        "ratio_pfus_pbrem": ratio_fb,
        "N_neutrons": N_n_final,
        "N_tritium": N_T_final,
        "E_fus_J": E_fus_total,
        "E_heat_J": E_heat_final,
        "E_elec_J": E_elec_final,
        "T_keV_arr": T_keV_arr,
        "n_arr": n_i_arr,
        "P_fus_arr": P_fus_arr,
        "t_arr": t,
        "V_arr": V_arr_safe,
    }


def run(
    T_pre_keV: float,
    T_post_keV: float,
    pulse_width_s: float,
    *,
    P_heat_W: float = 0.0,
    eta_direct: float = 0.0,
    N_D: float | None = None,
    N_He3: float | None = None,
    tau_E_s: float | None = None,
    Z_eff: float | None = None,
    n_eval: int = 500,
    fill: float = 1.0,
    offset_ms: float = 0.0,
    disable_plasma_losses: bool = False,
) -> dict[str, Any]:
    """
    Run a single FRC compress-burn-expand cycle and return diagnostics. 3E.3

    Integrates the 8-state ODE (B_drive → compression → burn → expansion) with
    SciPy Radau (Assumption A2) and returns the full time series plus every
    Single Pulse KPI computed from the trajectory.

    Args:
        T_pre_keV:    pre-compression ion temperature [keV]
        T_post_keV:   target burn temperature after compression [keV]
        pulse_width_s: active burn window (hold at peak B) [s]
        P_heat_W:     auxiliary heating power during burn [W]
        eta_direct:   direct conversion efficiency [dimensionless] (user-supplied, A11)
                      ⚠ Helion's real η_direct is proprietary — always user-supplied
        N_D:          plasma D inventory [atoms]; None → from fill × HELION_N_REF_CM3
        N_He3:        plasma He-3 inventory [atoms]; None → from fill × HELION_N_REF_CM3
        tau_E_s:      confinement time [s]; None → HELION_TAU_E_S
        Z_eff:        effective charge; None → HELION_Z_EFF_0
        n_eval:       number of output time points
        fill:         fill density factor [dimensionless]
        offset_ms:    timing offset before compression (asymmetric end timing) [ms]
        disable_plasma_losses: TEMP DIAGNOSTIC — zero P_brem and P_transport in W ODE RHS

    Returns:
        dict with keys:
          sol         — scipy OdeResult
          t_ms        — time array [ms]
          T_keV       — ion temperature trajectory [keV]
          n_cm3       — ion density trajectory [cm⁻³]
          W_J         — plasma energy trajectory [J]
          P_fus_W     — total fusion power trajectory [W]
          B_T         — magnetic drive field trajectory (normalised) [T]
          kpis        — dict of scalar KPIs (for KPI table)
          params      — params dict used for this run

    Raises:
        RuntimeError: if Radau integration fails
    """
    _tau_E = tau_E_s if tau_E_s is not None else HELION_TAU_E_S
    _Z_eff = Z_eff if Z_eff is not None else HELION_Z_EFF_0
    _P_heat = float(P_heat_W)  # 0.0 = no auxiliary heating (correct for pure magnetic compression)
    V_0 = HELION_VOLUME_CM3

    # Build particle inventories
    n_pre = fill * HELION_N_REF_CM3
    _N_D = N_D if N_D is not None else 0.5 * n_pre * V_0
    _N_He3 = N_He3 if N_He3 is not None else 0.5 * n_pre * V_0

    # Build params dict (3E.1 parameterisation)
    params = build_params(
        T_pre_keV=T_pre_keV,
        T_post_keV=T_post_keV,
        hold_ms=pulse_width_s * 1e3,
        offset_ms=offset_ms,
        fill=fill,
        eta_direct=eta_direct,
        P_heat_W=_P_heat,
        tau_E_s=_tau_E,
        Z_eff=_Z_eff,
        volume_cm3=V_0,
    )

    params["disable_plasma_losses"] = disable_plasma_losses

    # Override hold duration from explicit pulse_width_s
    params["t_comp_end_s"] = params["t_comp_start_s"] + (params["t_comp_end_s"] - params["t_comp_start_s"])
    params["t_burn_end_s"] = params["t_comp_end_s"] + pulse_width_s
    params["t_end_s"] = params["t_burn_end_s"] + (params["t_comp_end_s"] - params["t_comp_start_s"])

    # Build initial state
    y0, _ = build_initial_state(T_pre_keV, T_post_keV, _N_D, _N_He3, V_0)

    # Time evaluation points (dense over merge + compression + burn + expansion)
    t0 = 0.0
    tf = params["t_end_s"] * 1.02  # slight overshoot for clean end
    t_eval = np.linspace(t0, tf, n_eval)

    # Integrate (Radau, Assumption A2) — 3E.3
    sol = run_pulse((t0, tf), y0, params, t_eval=t_eval)

    # Post-process trajectory into KPIs — 3E.3
    kpis = _trajectory_kpis(sol, params)

    # B(t) trajectory — rescaled from normalised compression units to physical Tesla.
    # B_drive_func returns a normalised field: B_guide=1.0, B_peak=ε (compression ratio).
    # The physical field at peak compression is B_at_beta1 [T] from the β=1 equilibrium
    # condition (computed in _trajectory_kpis). Applying scale = B_at_beta1 / ε to the
    # whole array converts it to Tesla so the plot peak equals the "Peak B (β=1)" KPI.
    B_arr = np.array([B_drive_func(t, params)[0] for t in sol.t])
    _B_peak_norm = params["B_peak_T"]   # = ε (normalised, not Tesla)
    _B_peak_phys = kpis["B_at_beta1_T"]
    if _B_peak_norm > 0.0:
        B_arr = B_arr * (_B_peak_phys / _B_peak_norm)

    return {
        "sol": sol,
        "t_ms": sol.t * 1e3,
        "T_keV": kpis["T_keV_arr"],
        "n_cm3": kpis["n_arr"],
        "W_J": sol.y[IDX_W],
        "P_fus_W": kpis["P_fus_arr"],
        "B_T": B_arr,
        "kpis": kpis,
        "params": params,
    }
