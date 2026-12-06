# helion/modes/multi_pulse.py — Multi-pulse (N-pulse sequence) mode orchestrator.
# Chains N single pulses with cool-down intervals; state carries across pulses.
# Spec refs: Eqs II.2.1–II.2.5 (accumulating fuel depletion + power output over N pulses).

from __future__ import annotations

from typing import Any

import numpy as np

import helion.modes.single_pulse as _sp
from helion.config import (
    HELION_N_D_INIT,
    HELION_N_HE3_INIT,
    HELION_P_HEAT_W,
    HELION_TAU_E_S,
    HELION_Z_EFF_0,
    M_HE3_G_PER_MOL,
    N_AVOGADRO,
)
from helion.core.pulse_solver import IDX_N_D, IDX_N_HE3


# ── 3F.1: Cached per-pulse evaluator ─────────────────────────────────────────
# Module-level dict keyed by rounded (hashable) parameter tuple.
_PULSE_CACHE: dict[tuple, dict] = {}


def evaluate_pulse(inputs: dict[str, Any]) -> dict[str, Any]:
    """
    3F.1 — Cached per-pulse evaluator. Eqs II.1.1–II.2.4.

    Runs the single-pulse Radau ODE once per distinct input set.
    Subsequent calls with identical inputs (to 8 significant figures) return
    the cached result — key benefit when burnup per pulse is negligible.

    Args:
        inputs: dict with keys:
            T_pre_keV [keV], T_post_keV [keV], pulse_width_s [s],
            P_heat_W [W] (optional), eta_direct [dimensionless] (optional),
            N_D [atoms] (optional), N_He3 [atoms] (optional),
            tau_E_s [s] (optional), Z_eff [dimensionless] (optional),
            fill [dimensionless] (optional), offset_ms [ms] (optional)

    Returns:
        dict from single_pulse.run() (sol, kpis, params, T_keV, …)
    """
    # Resolve all optional keys to concrete defaults for a stable cache key
    T_pre   = float(inputs["T_pre_keV"])
    T_post  = float(inputs["T_post_keV"])
    pw_s    = float(inputs["pulse_width_s"])
    P_heat  = float(inputs.get("P_heat_W",   0.0))
    eta     = float(inputs.get("eta_direct",  0.0))
    N_D     = inputs.get("N_D")
    N_He3   = inputs.get("N_He3")
    tau_E   = inputs.get("tau_E_s")
    Z       = inputs.get("Z_eff")
    fill    = float(inputs.get("fill",        1.0))
    off_ms  = float(inputs.get("offset_ms",   0.0))

    # Resolve None → config defaults for the cache key
    key_N_D    = float(N_D)   if N_D   is not None else HELION_N_D_INIT
    key_N_He3  = float(N_He3) if N_He3 is not None else HELION_N_HE3_INIT
    key_tau_E  = float(tau_E) if tau_E is not None else HELION_TAU_E_S
    key_Z      = float(Z)     if Z     is not None else HELION_Z_EFF_0

    # 8 significant figures via :.8g to absorb floating-point noise
    cache_key = (
        f"{T_pre:.8g}", f"{T_post:.8g}", f"{pw_s:.8g}",
        f"{P_heat:.8g}", f"{eta:.8g}",
        f"{key_N_D:.8g}", f"{key_N_He3:.8g}",
        f"{key_tau_E:.8g}", f"{key_Z:.8g}",
        f"{fill:.8g}", f"{off_ms:.8g}",
    )

    if cache_key not in _PULSE_CACHE:
        _PULSE_CACHE[cache_key] = _sp.run(
            T_pre_keV=T_pre,
            T_post_keV=T_post,
            pulse_width_s=pw_s,
            P_heat_W=P_heat,
            eta_direct=eta,
            N_D=N_D,
            N_He3=N_He3,
            tau_E_s=tau_E,
            Z_eff=Z,
            fill=fill,
            offset_ms=off_ms,
        )

    return _PULSE_CACHE[cache_key]


# ── 3F.2: N-pulse accumulation loop ──────────────────────────────────────────

def _accumulate_pulses(
    n_pulses: int,
    base_inputs: dict[str, Any],
    N_D_bulk: float,
    N_He3_bulk: float,
) -> dict[str, Any]:
    """
    3F.2 — Accumulation loop over N sequential FRC pulses. Eqs II.2.1–II.2.4.

    Physical model: each pulse loads a fresh plasma from gas fill (in-plasma
    inventory derived from base_inputs["fill"] × n_ref × V). Per-pulse
    consumption is the fraction of that plasma that fuses. The bulk fuel
    reserves (N_D_bulk, N_He3_bulk — the annual supply) deplete with each
    pulse. Fusion energy, electricity, neutron yield, tritium produced, and
    He-3 consumption are accumulated into per-pulse NumPy arrays.

    Note: base_inputs must NOT contain "N_D" or "N_He3"; those in-plasma
    inventories are set by single_pulse.run() via the fill parameter.

    Args:
        n_pulses:    total number of pulses
        base_inputs: shared pulse parameters (no N_D / N_He3 — fresh plasma each pulse)
        N_D_bulk:    bulk deuterium annual reserve [atoms]
        N_He3_bulk:  bulk He-3 annual reserve [atoms]

    Returns:
        dict with per-pulse NumPy arrays and final bulk reserve state:
            E_fus_arr [J], E_elec_arr [J], E_heat_arr [J],
            N_neutron_arr [counts], N_tritium_arr [counts],
            N_He3_consumed_arr [atoms], N_D_final [atoms], N_He3_final [atoms]
    """
    E_fus_arr      = np.zeros(n_pulses)
    E_elec_arr     = np.zeros(n_pulses)
    E_heat_arr     = np.zeros(n_pulses)
    N_neutron_arr  = np.zeros(n_pulses)
    N_tritium_arr  = np.zeros(n_pulses)
    N_He3_cons_arr = np.zeros(n_pulses)

    N_D_res   = N_D_bulk
    N_He3_res = N_He3_bulk

    for i in range(n_pulses):
        # Fresh plasma each pulse — no N_D/N_He3 override; fill-based defaults apply
        result = evaluate_pulse(base_inputs)
        kpis   = result["kpis"]
        sol    = result["sol"]

        E_fus_arr[i]     = kpis["E_fus_J"]
        E_elec_arr[i]    = kpis["E_elec_J"]
        E_heat_arr[i]    = kpis["E_heat_J"]
        N_neutron_arr[i] = kpis["N_neutrons"]
        N_tritium_arr[i] = kpis["N_tritium"]

        # Per-pulse plasma He-3 consumed: Δ = in-plasma initial − in-plasma final
        # Subtracted from the annual bulk reserve (Eq II.2.1b)
        N_He3_p0 = float(max(sol.y[IDX_N_HE3, 0],  0.0))
        N_He3_pf = float(max(sol.y[IDX_N_HE3, -1], 0.0))
        N_D_p0   = float(max(sol.y[IDX_N_D,   0],  0.0))
        N_D_pf   = float(max(sol.y[IDX_N_D,   -1], 0.0))

        dN_He3 = max(N_He3_p0 - N_He3_pf, 0.0)
        dN_D   = max(N_D_p0   - N_D_pf,   0.0)
        N_He3_cons_arr[i] = dN_He3

        # Deplete bulk reserves
        N_He3_res = max(N_He3_res - dN_He3, 0.0)
        N_D_res   = max(N_D_res   - dN_D,   0.0)

    return {
        "E_fus_arr":           E_fus_arr,
        "E_elec_arr":          E_elec_arr,
        "E_heat_arr":          E_heat_arr,
        "N_neutron_arr":       N_neutron_arr,
        "N_tritium_arr":       N_tritium_arr,
        "N_He3_consumed_arr":  N_He3_cons_arr,
        "N_D_final":           N_D_res,
        "N_He3_final":         N_He3_res,
    }


# ── 3F.3: System KPIs ────────────────────────────────────────────────────────

def _system_kpis(
    accum: dict[str, Any],
    n_pulses: int,
    f_rep: float,
) -> dict[str, float]:
    """
    3F.3 — Compute system-level KPIs from per-pulse accumulation arrays.

    Does NOT modify accum arrays. Eqs II.2.4–II.2.5, II.2.2.

    Args:
        accum:    output of _accumulate_pulses (per-pulse arrays)
        n_pulses: total pulse count
        f_rep:    repetition rate [Hz]

    Returns:
        dict of scalar KPIs:
            P_net_W           — net electrical power [W]  (Eq II.2.5 − recirc)
            P_gross_W         — gross DEC electrical output [W]  (Eq II.2.5)
            P_recirc_W        — recirculating (input) power [W]
            f_recirc          — recirculating power fraction [dimensionless]
            Q_eng_avg         — cycle-averaged wall-plug Q [dimensionless]
            Q_wall_arr        — per-pulse wall-plug Q array (for distribution display)
            E_fus_total_J     — cumulative fusion energy [J]
            E_elec_total_J    — cumulative recovered electricity [J]
            E_heat_total_J    — cumulative input energy [J]
            N_neutrons_total  — cumulative neutron yield [counts]
            N_tritium_total   — cumulative tritium produced [atoms]
            he3_rate_g_per_s  — He-3 consumption rate [g/s]  (Eq II.2.2)
    """
    E_elec = accum["E_elec_arr"]  # per-pulse DEC-recovered electricity [J]
    E_heat = accum["E_heat_arr"]  # per-pulse energy input [J]

    mean_E_elec = float(np.mean(E_elec))
    mean_E_heat = float(np.mean(E_heat))

    # Eq II.2.5: P_avg = E_elec_per_pulse × R_pulse [W]
    P_gross_W  = mean_E_elec * f_rep        # gross DEC output rate [W]
    P_recirc_W = mean_E_heat * f_rep        # recirculating input power [W]
    P_net_W    = P_gross_W - P_recirc_W     # net electrical power [W]

    f_recirc = P_recirc_W / P_gross_W if P_gross_W > 0.0 else float("nan")

    # Cycle-averaged wall-plug Q (Eq II.2.4c: Q_eng = E_elec / E_heat for each pulse)
    with np.errstate(invalid="ignore", divide="ignore"):
        Q_wall_arr = np.where(E_heat > 0.0, (E_elec - E_heat) / E_heat, np.nan)
    Q_eng_avg = float(np.nanmean(Q_wall_arr))

    # Eq II.2.2: Ṁ_He3 = R_pulse · N_fus_per_pulse · M_He3 / N_A [g/s]
    total_time_s     = n_pulses / f_rep
    N_He3_total_cons = float(np.sum(accum["N_He3_consumed_arr"]))
    he3_rate_g_per_s = (
        N_He3_total_cons * M_HE3_G_PER_MOL / N_AVOGADRO / total_time_s
        if total_time_s > 0.0 else 0.0
    )

    return {
        "P_net_W":           P_net_W,
        "P_gross_W":         P_gross_W,
        "P_recirc_W":        P_recirc_W,
        "f_recirc":          f_recirc,
        "Q_eng_avg":         Q_eng_avg,
        "Q_wall_arr":        Q_wall_arr,
        "E_fus_total_J":     float(np.sum(accum["E_fus_arr"])),
        "E_elec_total_J":    float(np.sum(E_elec)),
        "E_heat_total_J":    float(np.sum(E_heat)),
        "N_neutrons_total":  float(np.sum(accum["N_neutron_arr"])),
        "N_tritium_total":   float(np.sum(accum["N_tritium_arr"])),
        "he3_rate_g_per_s":  he3_rate_g_per_s,
    }


# ── Public run() ──────────────────────────────────────────────────────────────

def run(
    n_pulses: int,
    r_pulse_hz: float,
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
    points_per_pulse: int = 200,
) -> dict[str, Any]:
    """
    Run N sequential FRC pulses and return concatenated time-series diagnostics.

    Orchestrates 3F.1 (caching), 3F.2 (accumulation), and 3F.3 (system KPIs).

    Args:
        n_pulses:        number of pulses to simulate
        r_pulse_hz:      pulse repetition rate [Hz]
        T_pre_keV:       pre-compression temperature [keV]
        T_post_keV:      target burn temperature [keV]
        pulse_width_s:   active burn window [s]
        P_heat_W:        auxiliary heating [W]
        eta_direct:      direct conversion efficiency [dimensionless] (user-supplied, A11)
        N_D:             initial D inventory [atoms]; None → helion/config default
        N_He3:           initial He-3 inventory [atoms]; None → helion/config default
        tau_E_s:         confinement time [s]; None → helion/config default
        Z_eff:           effective charge; None → helion/config default
        points_per_pulse: (reserved for future time-series concat; unused in caching path)

    Returns:
        dict with keys:
            per_pulse     — list of per-pulse dicts (pulse number + raw quantities)
            pulse_boundaries — [s] array of length n_pulses+1
            sys_kpis      — scalar system KPIs from 3F.3
            accum         — raw per-pulse NumPy arrays from 3F.2
            first_pulse_kpis — single-pulse KPI dict from pulse 1 (for table header)
            n_pulses      — echo
            r_pulse_hz    — echo
            N_D_final     — [atoms] fuel inventory after last pulse
            N_He3_final   — [atoms] fuel inventory after last pulse

    Raises:
        RuntimeError: if any single-pulse Radau integration fails
    """
    _N_D    = float(N_D)    if N_D    is not None else HELION_N_D_INIT
    _N_He3  = float(N_He3)  if N_He3  is not None else HELION_N_HE3_INIT
    _P_heat = float(P_heat_W)  # 0.0 = no auxiliary heating (correct for pure magnetic compression)

    base_inputs: dict[str, Any] = {
        "T_pre_keV":    T_pre_keV,
        "T_post_keV":   T_post_keV,
        "pulse_width_s": pulse_width_s,
        "P_heat_W":     _P_heat,
        "eta_direct":   eta_direct,
        "tau_E_s":      tau_E_s,
        "Z_eff":        Z_eff,
        "fill":         1.0,
        "offset_ms":    0.0,
    }

    # Evaluate first pulse with fresh-plasma defaults (cached; reused in 3F.2 loop)
    first_result = evaluate_pulse(base_inputs)

    # 3F.2: accumulate over N pulses
    accum = _accumulate_pulses(n_pulses, base_inputs, _N_D, _N_He3)

    # 3F.3: derive system KPIs (does not touch accum arrays)
    sys_kpis = _system_kpis(accum, n_pulses, r_pulse_hz)

    per_pulse = [
        {
            "pulse":           i + 1,
            "E_fus_J":         float(accum["E_fus_arr"][i]),
            "E_elec_J":        float(accum["E_elec_arr"][i]),
            "E_heat_J":        float(accum["E_heat_arr"][i]),
            "N_neutrons":      float(accum["N_neutron_arr"][i]),
            "N_tritium":       float(accum["N_tritium_arr"][i]),
            "N_He3_consumed":  float(accum["N_He3_consumed_arr"][i]),
        }
        for i in range(n_pulses)
    ]

    # Pulse boundary timestamps: each pulse occupies one full period [s]
    pulse_period_s = 1.0 / r_pulse_hz
    pulse_boundaries = np.arange(n_pulses + 1) * pulse_period_s

    return {
        "per_pulse":          per_pulse,
        "pulse_boundaries":   pulse_boundaries,
        "sys_kpis":           sys_kpis,
        "accum":              accum,
        "first_pulse_kpis":   first_result["kpis"],
        "first_pulse_params": first_result["params"],
        "n_pulses":           n_pulses,
        "r_pulse_hz":         r_pulse_hz,
        "N_D_final":          accum["N_D_final"],
        "N_He3_final":        accum["N_He3_final"],
    }
