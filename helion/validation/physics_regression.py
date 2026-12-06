# helion/validation/physics_regression.py
# Physics regression suite for the Helion FRC digital twin.
#
# Six invariant checks run across all five preset scenarios:
#   R1 — Pfus/Pbrem ratio order 1-10 at D-He3 burn temperatures
#   R2 — Peak T bounded by compression target (loose always; tight when Q_sci < 0.1)
#   R3 — Effective tau_E never exceeds hold duration
#   R4 — Neutron yield >= net tritium inventory
#   R5 — Beta computed consistently from n, T, B via K_BETA formula
#   R6 — Energy conservation across Radau trajectory (closure < 5% relative)
#
# Spec refs: Eqs II.1.2b-c (W ODE, bremsstrahlung), II.1.4 (compression),
#            II.2.1 (fuel depletion), II.2.3 (D-D reactions), II.2.6 (dpa).
#
# Called from:
#   helion/app/ui_main.py::_run_validation()  — Validate tab in the Streamlit UI
#   tests/validation/test_helion_preset_regression.py  — pytest suite (fails loudly)
#
# Design principle: every check produces a result dict whether or not the condition
# fires, so the CI table always has a row for every invariant × preset combination.

from __future__ import annotations

import math
from typing import Any

import numpy as np

# ── Charged-particle fraction constants (mirror of pulse_solver._F_CHARGED_DD_HE3N) ──
# D-D He3+n: neutron carries ~75% of 3.27 MeV, He3 keeps ~25%.
_F_CHARGED_DD_HE3N: float = 0.25

# ── Energy conservation tolerance ──────────────────────────────────────────────
# Trapezoid integration over 500 output points introduces O(h²) error.
# 5% relative tolerance accommodates both integration error and ODE stepping error.
_ENERGY_CONS_TOL: float = 0.05

# ── Pfus/Pbrem acceptable band ──────────────────────────────────────────────────
# At D-He3 burn temperatures (50–200 keV), the fusion power density should
# dominate bremsstrahlung but not by orders of magnitude.  Values outside [0.1, 200]
# almost always indicate a unit error (e.g. C_BREM at SI vs cm-consistent).
_PFUS_PBREM_LO: float = 0.1
_PFUS_PBREM_HI: float = 200.0

# ── Temperature bound multipliers ───────────────────────────────────────────────
_T_PEAK_ABS_HI_FACTOR: float  = 10.0  # unconditional: T_peak must be < 10 × T_post
_T_PEAK_LOW_Q_FACTOR: float   = 1.5   # tight bound: applies only when Q_sci < 0.1
_Q_SCI_LOW_THRESHOLD: float   = 0.1   # threshold below which tight T_peak bound applies


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

def _chk(
    group: str,
    name: str,
    expected: Any,
    actual: Any,
    unit: str,
    *,
    passed: bool,
    message: str = "",
) -> dict:
    return {
        "group": group,
        "name": name,
        "expected": expected,
        "actual": actual,
        "unit": unit,
        "passed": passed,
        "message": message,
    }


def _run_single_pulse(preset_key: str, preset_values: dict) -> dict:
    """Run single_pulse.run() using the values from a preset dict."""
    import helion.modes.single_pulse as _sp

    T_pre     = float(preset_values["helion_pulse_speed_kev"])
    T_post    = float(preset_values["helion_magnet_strength_kev"])
    hold_ms   = float(preset_values["helion_hold_duration_ms"])
    fill      = float(preset_values["helion_fill_density"])
    eta_dec   = float(preset_values["helion_eta_dec"])
    offset_ms = float(preset_values.get("helion_pulse_offset_ms", 0.0))

    return _sp.run(
        T_pre_keV=T_pre,
        T_post_keV=T_post,
        pulse_width_s=hold_ms * 1e-3,
        P_heat_W=0.0,  # presets do not use auxiliary heating
        eta_direct=eta_dec,
        fill=fill,
        offset_ms=offset_ms,
        n_eval=500,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Check R1 — Pfus / Pbrem ratio in physically expected band
# ─────────────────────────────────────────────────────────────────────────────

def _check_r1_pfus_pbrem(group: str, kpis: dict, params: dict) -> list[dict]:
    """
    R1: Pfus/Pbrem at ODE peak conditions must be in [0.1, 200]. Eq II.1.2c, 3C.3

    Catches unit errors: C_BREM at SI value (5.34e-37) would give ratio ~1e6;
    at cm-consistent value (5.34e-31) gives ratio ~2-10 at D-He3 burn temperatures.
    """
    from helion.physics.energy_balance import pfus_pbrem_ratio

    ratio = float(kpis["ratio_pfus_pbrem"])
    T_peak = float(kpis["T_peak_keV"])
    n_peak = float(kpis["n_peak_cm3"])
    Z_eff  = float(params["Z_eff"])

    # Cross-check: recompute directly from peak conditions to catch stale KPI
    ratio_recomputed = pfus_pbrem_ratio(n_peak, T_peak, Z_eff) if n_peak > 0.0 else 0.0

    checks = [
        _chk(
            group,
            f"R1a Pfus/Pbrem in [{_PFUS_PBREM_LO:.1f}, {_PFUS_PBREM_HI:.0f}]",
            f"[{_PFUS_PBREM_LO}, {_PFUS_PBREM_HI}]",
            f"{ratio:.3f}",
            "dimensionless",
            passed=math.isfinite(ratio) and _PFUS_PBREM_LO <= ratio <= _PFUS_PBREM_HI,
            message=(
                f"ratio={ratio:.4g} outside expected band — likely C_BREM unit error"
                if not (_PFUS_PBREM_LO <= ratio <= _PFUS_PBREM_HI) else ""
            ),
        ),
        _chk(
            group,
            "R1b Pfus/Pbrem KPI consistent with recomputed value",
            f"{ratio_recomputed:.4g}",
            f"{ratio:.4g}",
            "dimensionless",
            passed=abs(ratio - ratio_recomputed) / max(abs(ratio_recomputed), 1e-30) < 1e-4,
            message="KPI value disagrees with direct recomputation from peak n, T",
        ),
    ]
    return checks


# ─────────────────────────────────────────────────────────────────────────────
# Check R2 — Peak temperature bounded by compression target
# ─────────────────────────────────────────────────────────────────────────────

def _check_r2_peak_temperature(group: str, kpis: dict, params: dict) -> list[dict]:
    """
    R2: Peak T <= 10×T_post always; <= 1.5×T_post when Q_sci < 0.1. Eq II.1.4a

    The ODE compression brings T to T_post; fusion heating may raise it further.
    A factor of 10 catches numerical runaway (e.g., unit error in energy deposition).
    When Q_sci < 0.1, fusion heating is negligible, so T_peak should stay near T_post.
    """
    T_peak = float(kpis["T_peak_keV"])
    T_post = float(params["T_post_keV"])
    Q_sci  = float(kpis["Q_sci"]) if math.isfinite(kpis["Q_sci"]) else float("inf")

    loose_bound = _T_PEAK_ABS_HI_FACTOR * T_post
    tight_bound = _T_PEAK_LOW_Q_FACTOR * T_post
    q_low = Q_sci < _Q_SCI_LOW_THRESHOLD

    checks = [
        _chk(
            group,
            f"R2a T_peak <= {_T_PEAK_ABS_HI_FACTOR:.0f}×T_post (always)",
            f"<= {loose_bound:.1f} keV",
            f"{T_peak:.2f} keV",
            "keV",
            passed=T_peak <= loose_bound,
            message=f"T_peak={T_peak:.1f} keV exceeds {_T_PEAK_ABS_HI_FACTOR:.0f}×T_post={loose_bound:.1f} keV — fusion runaway or numerical error",
        ),
    ]

    if q_low:
        checks.append(_chk(
            group,
            f"R2b T_peak <= {_T_PEAK_LOW_Q_FACTOR}×T_post when Q_sci={Q_sci:.4f} < {_Q_SCI_LOW_THRESHOLD}",
            f"<= {tight_bound:.1f} keV",
            f"{T_peak:.2f} keV",
            "keV",
            passed=T_peak <= tight_bound,
            message=(
                f"T_peak={T_peak:.1f} keV > {_T_PEAK_LOW_Q_FACTOR}×T_post={tight_bound:.1f} keV "
                f"despite negligible fusion gain (Q_sci={Q_sci:.4f})"
            ),
        ))
    else:
        checks.append(_chk(
            group,
            f"R2b T_peak <= {_T_PEAK_LOW_Q_FACTOR}×T_post when Q_sci < {_Q_SCI_LOW_THRESHOLD} [SKIPPED]",
            f"N/A",
            f"Q_sci={Q_sci:.3f} >= {_Q_SCI_LOW_THRESHOLD}",
            "dimensionless",
            passed=True,
            message="Condition Q_sci < 0.1 not met — tight T_peak bound not applied",
        ))

    return checks


# ─────────────────────────────────────────────────────────────────────────────
# Check R3 — tau_E_eff never exceeds hold duration
# ─────────────────────────────────────────────────────────────────────────────

def _check_r3_tau_e_le_hold(group: str, kpis: dict, params: dict) -> list[dict]:
    """
    R3: tau_E_eff <= hold_duration. Eq per losses.frc_tau_e_eff hard cap.

    The FRC plasma is machine-terminated at t_burn_end; the effective confinement
    time cannot exceed the hold window regardless of Bohm scaling prediction.
    Catches regressions where the tau_E cap is accidentally removed.
    """
    tau_E_eff  = float(kpis["tau_E_eff_s"])
    hold_s     = float(params["t_burn_end_s"]) - float(params["t_comp_end_s"])

    passed = tau_E_eff <= hold_s * (1.0 + 1e-9)  # tiny tolerance for float rounding

    return [_chk(
        group,
        "R3 tau_E_eff <= hold_duration",
        f"<= {hold_s * 1e3:.2f} ms",
        f"{tau_E_eff * 1e3:.4f} ms",
        "ms",
        passed=passed,
        message=(
            f"tau_E_eff={tau_E_eff * 1e3:.4f} ms exceeds hold={hold_s * 1e3:.2f} ms — "
            "hard cap in frc_tau_e_eff may have been removed"
            if not passed else ""
        ),
    )]


# ─────────────────────────────────────────────────────────────────────────────
# Check R4 — Neutron yield >= net tritium inventory
# ─────────────────────────────────────────────────────────────────────────────

def _check_r4_neutrons_ge_tritium(group: str, kpis: dict) -> list[dict]:
    """
    R4: N_neutrons >= max(N_tritium, 0). Derived from Eqs II.2.3 D-D branch accounting.

    D-D reactions:
      He3+n branch  → adds one neutron, no tritium
      T+p   branch  → adds one tritium, no neutron (before D-T burn)
      D-T burn      → adds one neutron, consumes one tritium

    So: dN_n/dt = R_DD_he3n + R_DT
        dN_T/dt = R_DD_tp   - R_DT

    Cumulative: N_n - N_T = ∫(R_DD_he3n + 2·R_DT - R_DD_tp) dt
    Since R_DD_he3n ≈ R_DD_tp (charge symmetry) and R_DT >= 0,
    this integral is always >= 0 → N_n >= N_T.
    """
    N_n = float(kpis["N_neutrons"])
    N_T = float(kpis["N_tritium"])
    net_T = max(N_T, 0.0)

    passed = N_n >= net_T - 1.0  # -1 for rounding in discrete counting

    return [_chk(
        group,
        "R4 N_neutrons >= max(N_tritium, 0)",
        f">= {net_T:.3e}",
        f"{N_n:.3e}",
        "atoms",
        passed=passed,
        message=(
            f"N_n={N_n:.3e} < N_T={net_T:.3e} — D-D branch accounting is inconsistent"
            if not passed else ""
        ),
    )]


# ─────────────────────────────────────────────────────────────────────────────
# Check R5 — Beta computed consistently from n, T, B
# ─────────────────────────────────────────────────────────────────────────────

def _check_r5_beta_consistency(group: str, kpis: dict, sol: Any, params: dict) -> list[dict]:
    """
    R5: beta_val KPI and B_at_beta1 are both consistent with the K_BETA formula. 3B.3

    beta = K_BETA * n * (Ti + Te) / B²   (Ti = Te, single-T approximation A1)

    R5a — beta_val KPI equals (B_at_beta1 / B_max)²
          Peak β is defined at V_min (peak compression) using the same n, T as B_at_beta1.

    R5b — B_at_beta1² == K_BETA·n_at_Vmin·2·T_at_Vmin  (exact to float precision)
          B_at_beta1 is defined as sqrt(K_BETA·n_at_Vmin·2T_at_Vmin) in _trajectory_kpis.
          This check re-extracts n_at_Vmin and T_at_Vmin directly from the sol trajectory
          to verify the formula is applied correctly (not using n_peak/T_peak which may
          differ — fusion heating raises T during the hold, so T_peak > T_at_Vmin).
    """
    from helion.config import HELION_B_MAX_T, K_BETA, KEV_TO_J
    from helion.core.pulse_solver import IDX_N_D, IDX_N_HE3, IDX_V, IDX_W
    from helion.physics.compression import beta_from_required_field

    B_at_beta1_kpi = float(kpis["B_at_beta1_T"])
    beta_kpi = float(kpis["beta_val"])

    # R5a: beta_val == (B_at_beta1 / B_max)²
    beta_recomputed = beta_from_required_field(B_at_beta1_kpi, HELION_B_MAX_T)
    r5a_rel_err = abs(beta_recomputed - beta_kpi) / max(abs(beta_kpi), 1e-30)

    checks = [_chk(
        group,
        "R5a beta_val == (B_at_beta1 / B_max)²",
        f"{beta_recomputed:.6g}",
        f"{beta_kpi:.6g}",
        "dimensionless",
        passed=r5a_rel_err < 1e-5,
        message=(
            f"beta KPI={beta_kpi:.4g} disagrees with (B_at_beta1/B_max)²={beta_recomputed:.4g} "
            f"(rel_err={r5a_rel_err:.2e}) — Peak β not tied to B_at_beta1 KPI"
            if r5a_rel_err >= 1e-5 else ""
        ),
    )]

    # R5b: B_at_beta1² == K_BETA·n_at_Vmin·2·T_at_Vmin  (should be exact by definition)
    # Re-extract n_at_Vmin and T_at_Vmin from sol at the minimum-volume time step,
    # exactly as _trajectory_kpis does (IDX_V argmin → n_at_peak_B, T_at_peak_B).
    try:
        V_arr   = np.maximum(sol.y[IDX_V], params["V_0_cm3"] * 1e-4)
        V_min_idx = int(np.argmin(V_arr))
        N_D_vm  = max(float(sol.y[IDX_N_D,   V_min_idx]), 0.0)
        N_He3_vm = max(float(sol.y[IDX_N_HE3, V_min_idx]), 0.0)
        W_vm    = max(float(sol.y[IDX_W,     V_min_idx]), 0.0)
        V_vm    = float(V_arr[V_min_idx])
        N_tot_vm = max(N_D_vm + N_He3_vm, 1.0)
        n_vm    = N_tot_vm / V_vm                            # [cm⁻³] at V_min
        T_vm    = W_vm / (1.5 * N_tot_vm * KEV_TO_J)        # [keV] at V_min

        B_at_beta1_kpi = float(kpis["B_at_beta1_T"])
        B_vm_formula   = math.sqrt(K_BETA * n_vm * 2.0 * T_vm) if (n_vm > 0.0 and T_vm > 0.0) else 0.0
        b_rel_err = abs(B_at_beta1_kpi - B_vm_formula) / max(B_at_beta1_kpi, 1e-30)

        checks.append(_chk(
            group,
            "R5b B_at_beta1 == sqrt(K_BETA·n_Vmin·2T_Vmin)",
            f"{B_vm_formula:.4f} T",
            f"{B_at_beta1_kpi:.4f} T",
            "T",
            passed=b_rel_err < 1e-4,   # exact by definition; float tolerance only
            message=(
                f"B_at_beta1={B_at_beta1_kpi:.4f} T vs formula at V_min={B_vm_formula:.4f} T "
                f"(rel_err={b_rel_err:.2e}) — B_at_beta1 not computed from K_BETA·n·2T at V_min"
                if b_rel_err >= 1e-4 else ""
            ),
        ))
    except Exception as exc:
        checks.append(_chk(
            group, "R5b B_at_beta1 consistency [extraction error]",
            "success", str(exc), "—",
            passed=False,
            message=f"Could not extract n/T at V_min from sol: {exc}",
        ))

    return checks


# ─────────────────────────────────────────────────────────────────────────────
# Check R6 — Energy conservation across the Radau trajectory
# ─────────────────────────────────────────────────────────────────────────────

def _check_r6_energy_conservation(group: str, sol: Any, kpis: dict, params: dict) -> list[dict]:
    """
    R6: Energy closure across the Radau ODE trajectory. Eqs II.1.2, 3E.2

    Integrand derivation (from ODE RHS):
      dW/dt = P_compress + P_merge + P_fus_charged + P_heat − P_brem − P_transport

    Integrating over the full pulse and using the E_heat ODE:
      dE_heat/dt = max(P_compress, 0) + P_merge + P_heat

    One can show that:
      W_f − W_0 = E_heat_final − E_comp_out + E_fus_charged − E_brem − E_transport

    where:
      E_heat_final = sol.y[IDX_E_HEAT, -1]          (ODE state, includes merge)
      E_comp_out   = ∫ max(−P_compress, 0) dt        (expansion energy extracted)
      E_fus_charged = ∫ P_fus_charged dt             (charged-particle fusion only)
      E_brem        = ∫ p_brem(n_e, T, Z_eff)·V dt
      E_transport   = ∫ W/tau_E dt

    Reconstruction is via trapezoid quadrature over the 500-point output array.
    Tolerance: _ENERGY_CONS_TOL = 5% relative to max(E_heat_final, 1 J).

    When eta_direct > 0: E_comp_out = E_elec_final / eta_direct (exact from ODE state).
    When eta_direct = 0: E_comp_out reconstructed from B_drive_func trajectory.
    """
    from helion.config import (
        E_DD_HE3N_J, E_DD_TP_J, E_DHE3_J, E_DT_ALPHA_J, KEV_TO_J,
    )
    from helion.core.pulse_solver import (
        B_drive_func, IDX_E_ELEC, IDX_E_HEAT, IDX_N_D, IDX_N_HE3,
        IDX_N_T, IDX_V, IDX_W,
    )
    from helion.physics.losses import p_bremsstrahlung
    from helion.physics.reactivity import (
        bosch_hale_sigma_v,
        bosch_hale_sigma_v_dd_he3n,
        bosch_hale_sigma_v_dd_tp,
        bosch_hale_sigma_v_dt,
        dd_branching_tp,
    )

    t    = sol.t
    y    = sol.y
    tau_E = float(params["tau_E_s"])
    Z_eff = float(params["Z_eff"])
    V_floor = float(params["V_0_cm3"]) * 1e-4

    W_arr       = y[IDX_W]
    N_D_arr     = np.maximum(y[IDX_N_D],   0.0)
    N_He3_arr   = np.maximum(y[IDX_N_HE3], 0.0)
    N_T_arr     = np.maximum(y[IDX_N_T],   0.0)
    V_arr       = np.maximum(y[IDX_V],     V_floor)
    W_pos       = np.maximum(W_arr,        0.0)

    W_0              = float(W_arr[0])
    W_f              = float(W_arr[-1])
    E_heat_final     = float(y[IDX_E_HEAT, -1])
    E_elec_final     = float(y[IDX_E_ELEC, -1])
    eta_direct       = float(params["eta_direct"])

    # ── Reconstruct B(t) and dB/dt from B_drive_func ──────────────────────────
    B_vals  = np.array([B_drive_func(ti, params)[0] for ti in t], dtype=float)
    dB_vals = np.array([B_drive_func(ti, params)[1] for ti in t], dtype=float)
    B_safe  = np.maximum(B_vals, 1e-9)

    # ── P_compress and E_comp_out ──────────────────────────────────────────────
    P_compress_arr = (2.0 * W_pos / (3.0 * B_safe)) * dB_vals  # [W]
    P_comp_neg     = np.maximum(-P_compress_arr, 0.0)           # expansion phase only

    if eta_direct > 0.0:
        # Exact from ODE state (avoids trapezoid error in E_comp_out)
        E_comp_out = E_elec_final / eta_direct
    else:
        E_comp_out = float(np.trapezoid(P_comp_neg, t))

    # ── Temperature, density, electron density from trajectory ─────────────────
    N_tot_arr = np.maximum(N_D_arr + N_He3_arr, 1.0)
    T_keV_arr = W_pos / (1.5 * N_tot_arr * KEV_TO_J)  # [keV]
    n_D_arr   = N_D_arr   / V_arr                       # [cm⁻³]
    n_He3_arr = N_He3_arr / V_arr
    n_T_arr   = N_T_arr   / V_arr
    n_e_arr   = 1.5 * N_tot_arr / V_arr                 # quasi-neutral 50/50 D/He3

    # ── P_brem (W) and E_brem ──────────────────────────────────────────────────
    P_brem_arr = np.array([
        p_bremsstrahlung(n_e_arr[i], T_keV_arr[i], Z_eff) * V_arr[i]
        for i in range(len(t))
    ], dtype=float)
    E_brem_total = float(np.trapezoid(P_brem_arr, t))

    # ── P_transport (W) and E_transport ───────────────────────────────────────
    P_transport_arr = W_pos / tau_E if tau_E > 0.0 else np.zeros_like(W_pos)
    E_transport_total = float(np.trapezoid(P_transport_arr, t))

    # ── P_fus_charged (charged-particle deposition only) and E_fus_charged ────
    # Mirrors _frc_rhs charged fraction accounting exactly:
    #   D-He3 → He4+p : all charged (E_DHE3_J)
    #   D-D → T+p     : all charged (E_DD_TP_J)
    #   D-D → He3+n   : He3 only, ~25% (F_CHARGED_DD_HE3N * E_DD_HE3N_J)
    #   D-T → He4+n   : He4 only (E_DT_ALPHA_J); 14.07 MeV neutron escapes
    P_fus_charged_arr = np.zeros(len(t), dtype=float)
    for i in range(len(t)):
        Ti = T_keV_arr[i]
        if Ti >= 0.5:
            nd  = n_D_arr[i]
            nh  = n_He3_arr[i]
            nT  = n_T_arr[i]
            Vi  = V_arr[i]

            sv_DHe3    = bosch_hale_sigma_v(Ti)
            sv_DD_tp   = bosch_hale_sigma_v_dd_tp(Ti)
            sv_DD_he3n = bosch_hale_sigma_v_dd_he3n(Ti)
            sv_DT      = bosch_hale_sigma_v_dt(Ti)
            f_tp       = dd_branching_tp(Ti)

            R_DHe3     = nd * nh * sv_DHe3 * Vi
            R_DD_total = 0.5 * nd ** 2 * (sv_DD_tp + sv_DD_he3n) * Vi
            R_DD_tp    = R_DD_total * f_tp
            R_DD_he3n  = R_DD_total * (1.0 - f_tp)
            R_DT       = nd * nT * sv_DT * Vi

            P_fus_charged_arr[i] = (
                R_DHe3    * E_DHE3_J
                + R_DD_tp   * E_DD_TP_J
                + R_DD_he3n * _F_CHARGED_DD_HE3N * E_DD_HE3N_J
                + R_DT      * E_DT_ALPHA_J
            )

    E_fus_charged = float(np.trapezoid(P_fus_charged_arr, t))

    # ── Closure check ──────────────────────────────────────────────────────────
    # Expected: W_f − W_0 = E_heat_final − E_comp_out + E_fus_charged − E_brem − E_transport
    dW   = W_f - W_0
    rhs  = E_heat_final - E_comp_out + E_fus_charged - E_brem_total - E_transport_total
    residual = dW - rhs
    scale    = max(abs(E_heat_final), abs(E_fus_charged), 1.0)
    rel_err  = abs(residual) / scale

    passed = rel_err < _ENERGY_CONS_TOL

    breakdown = (
        f"dW={dW:.3e} J | "
        f"E_heat={E_heat_final:.3e} J | "
        f"E_comp_out={E_comp_out:.3e} J | "
        f"E_fus_ch={E_fus_charged:.3e} J | "
        f"E_brem={E_brem_total:.3e} J | "
        f"E_trans={E_transport_total:.3e} J | "
        f"residual={residual:.3e} J ({rel_err * 100:.2f}%)"
    )
    return [_chk(
        group,
        f"R6 Energy conservation (tol {_ENERGY_CONS_TOL * 100:.0f}%)",
        f"|residual|/scale < {_ENERGY_CONS_TOL}",
        f"{rel_err:.4f}",
        "relative",
        passed=passed,
        message=breakdown if not passed else breakdown,  # always log breakdown
    )]


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def run_preset_regression(preset_key: str, preset_values: dict) -> list[dict]:
    """
    Run all six physics invariant checks for one preset scenario.

    Args:
        preset_key:    HELION_PRESETS key (e.g. "nominal", "underdriven")
        preset_values: dict of slider values from the HelionPreset.values field

    Returns:
        list of check dicts with keys:
            group, name, expected, actual, unit, passed, message
    """
    T_post = float(preset_values["helion_magnet_strength_kev"])
    T_pre  = float(preset_values["helion_pulse_speed_kev"])
    hold_ms = float(preset_values["helion_hold_duration_ms"])

    group = f"5.{preset_key[:3].upper()}  {preset_key} (T_pre={T_pre:.1f}→T_post={T_post:.0f} keV, hold={hold_ms:.0f} ms)"

    checks: list[dict] = []

    try:
        result = _run_single_pulse(preset_key, preset_values)
    except Exception as exc:
        checks.append(_chk(
            group, "ODE run", "success", str(exc), "—",
            passed=False,
            message=f"single_pulse.run() raised {type(exc).__name__}: {exc}",
        ))
        return checks

    sol    = result["sol"]
    kpis   = result["kpis"]
    params = result["params"]

    checks.extend(_check_r1_pfus_pbrem(group, kpis, params))
    checks.extend(_check_r2_peak_temperature(group, kpis, params))
    checks.extend(_check_r3_tau_e_le_hold(group, kpis, params))
    checks.extend(_check_r4_neutrons_ge_tritium(group, kpis))
    checks.extend(_check_r5_beta_consistency(group, kpis, sol, params))
    checks.extend(_check_r6_energy_conservation(group, sol, kpis, params))

    return checks


def run_all_preset_regressions() -> list[dict]:
    """
    Run all six physics invariant checks across all five preset scenarios.

    Returns:
        Flat list of check dicts (30+ rows — 6 checks × 5 presets, some checks produce
        2 sub-checks so total may be higher).
    """
    from helion.app.presets import HELION_PRESETS

    all_checks: list[dict] = []
    for preset_key, preset in HELION_PRESETS.items():
        all_checks.extend(run_preset_regression(preset_key, preset.values))
    return all_checks
