# helion/modes/lifetime.py — 1-year core lifetime mode orchestrator.
# Implements 3G.1–3G.4: averaged integrator, degradation/DPA, tritium/He-3, economics.
# Calls multi_pulse.evaluate_pulse (3F.1) ONCE for per-pulse rates — no pulse ODE re-runs.
# Spec refs: Eqs II.2.1–II.2.7 (complete 1-year fuel + materials + power timeline).

from __future__ import annotations

from typing import Any

import numpy as np

from helion.config import (
    CAPITAL_COST_USD,
    DISCOUNT_RATE,
    FIXED_OM_USD_PER_YR,
    HE3_COST_USD_PER_G,
    HELION_P_HEAT_W,
    HELION_PULSE_WIDTH_S,
    HELION_R_PULSE_HZ,
    HELION_T_BURN_KEV,
    HELION_T_PRE_KEV,
    M_HE3_G_PER_MOL,
    N_AVOGADRO,
    PLANT_LIFE_YR,
    E_DD_HE3N_J,
)
from helion.core.lifetime_solver import run_lifetime as _run_lt_ode
from helion.core.pulse_solver import IDX_N_HE3, IDX_N_D, IDX_N_N, IDX_N_T
from helion.modes.multi_pulse import evaluate_pulse
from helion.physics import materials


_S_PER_YEAR: float = 365.25 * 86400.0

# Fraction of D+D→He3+n Q-value carried by the (wall-damaging) neutron.
_F_NEUTRON_DD: float = 0.75

# Number of dpa grid points for the Eq II.2.7 degradation-feedback table.
_DPA_GRID_N: int = 9


def _pulse_rates_at(
    base_inputs: dict[str, Any],
    r_hz: float,
    *,
    Z_eff: float | None = None,
    tau_E_s: float | None = None,
) -> dict[str, float]:
    """
    Per-pulse bulk depletion / production / dpa rates at given confinement state. Eqs II.2.1-7

    Re-evaluates one pulse (via the 3F cache) at the supplied Z_eff / τ_E and reduces
    the in-plasma deltas to machine-bulk rates. Used both for the undegraded (dpa=0)
    baseline and for each node of the dpa-indexed degradation-feedback grid.

    Args:
        base_inputs: shared pulse inputs (no N_D/N_He3 — fresh-plasma fill each pulse)
        r_hz:        pulse repetition rate [Hz]
        Z_eff:       effective charge for this node [dimensionless]; None → config default
        tau_E_s:     confinement time for this node [s]; None → config default

    Returns:
        dict: r_dN_D_bulk, r_dN_He3_bulk, r_N_T_prod [atoms/s]; dpa_rate_s [s⁻¹]; N_n_pp [counts]
    """
    inputs = dict(base_inputs)
    if Z_eff is not None:
        inputs["Z_eff"] = Z_eff
    if tau_E_s is not None:
        inputs["tau_E_s"] = tau_E_s

    sol = evaluate_pulse(inputs)["sol"]
    dN_He3_pp = float(max(sol.y[IDX_N_HE3, 0] - sol.y[IDX_N_HE3, -1], 0.0))
    dN_D_pp   = float(max(sol.y[IDX_N_D,   0] - sol.y[IDX_N_D,   -1], 0.0))
    N_T_pp    = float(max(sol.y[IDX_N_T,   -1], 0.0))
    N_n_pp    = float(max(sol.y[IDX_N_N,   -1], 0.0))

    P_n_avg_W = r_hz * N_n_pp * _F_NEUTRON_DD * E_DD_HE3N_J
    dpa_rate_s = materials.dpa_rate(materials.neutron_wall_loading(P_n_avg_W))

    return {
        "r_dN_D_bulk":   r_hz * dN_D_pp,
        "r_dN_He3_bulk": r_hz * dN_He3_pp,
        "r_N_T_prod":    r_hz * N_T_pp,
        "dpa_rate_s":    dpa_rate_s,
        "N_n_pp":        N_n_pp,
    }


def run(
    sim_years: float = 1.0,
    *,
    r_pulse_hz: float | None = None,
    T_burn_keV: float | None = None,
    eta_direct: float = 0.0,
    P_heat_W: float | None = None,
    pts_per_day: float = 2.0,
) -> dict[str, Any]:
    """
    Run the full Helion 1-year core lifetime simulation and return all diagnostics.

    3G.1 — Uses evaluate_pulse (3F.1) once for averaged per-pulse rates. The
    4-state Radau ODE (lifetime_solver) uses those constant rates — no pulse
    ODE re-runs per integration step.

    3G.2 — Tracks first-wall dpa and component cycle accumulation against
    rated lives (APPROXIMATION: see helion/config.py §Component rated cycle lives).

    3G.3 — Tritium inventory (production minus radioactive T-3 decay) and
    cumulative He-3 consumed from the machine bulk reserve.

    3G.4 — Capacity factor, lifetime energy delivered, LCOE, and wall-plug Q
    drift as Z_eff / τ_E degrade with dpa (re-evaluated via 3F's cache).

    Args:
        sim_years:   horizon [years]; must be > 0
        r_pulse_hz:  pulse repetition rate [Hz]; None → helion/config default
        T_burn_keV:  quasi-static burn temperature [keV]; None → helion/config default
        eta_direct:  direct energy conversion efficiency [dimensionless] (user-supplied, A11)
        P_heat_W:    auxiliary heating [W]; None → helion/config default
        pts_per_day: output resolution [points/day]

    Returns:
        dict with keys (all arrays indexed by t_days):
            t_days, t_years         — time axes
            N_D, N_He3, N_T, dpa   — ODE state arrays
            Z_eff_arr, tau_E_arr    — degraded confinement parameters (3G.2)
            Q_wall_arr              — wall-plug Q drift over lifetime (3G.4)
            P_elec_MW_arr           — net electrical power [MW] drift (3G.4)
            P_gross_MW_arr          — gross DEC power [MW]
            he3_consumed_mg         — cumulative He-3 consumed from bulk [mg] (3G.3)
            N_T_arr                 — tritium inventory array (3G.3)
            he3_rate_g_per_s        — He-3 consumption rate [g/s] (Eq II.2.2)
            N_neutrons_lifetime     — cumulative neutron yield over sim [counts]
            fluence_n_cm2           — first-wall neutron fluence [n/cm²] (Eq II.2.6a)
            total_pulses            — cumulative FRC pulse count
            component_life_pct      — min remaining component life [%] (3G.2)
            E_net_GJ                — total net energy delivered [GJ] (3G.4)
            CF                      — capacity factor [0–1] (3G.4)
            LCOE_USD_MWh            — levelized cost of electricity [$/MWh] (3G.4)
            r_pulse_hz, T_burn_keV, eta_direct, sim_years — echo

    Raises:
        RuntimeError: if ODE integration fails
    """
    # ── Resolve defaults ──────────────────────────────────────────────────────
    _r_hz = r_pulse_hz if r_pulse_hz is not None else HELION_R_PULSE_HZ
    _T    = T_burn_keV if T_burn_keV is not None else HELION_T_BURN_KEV
    _Ph   = P_heat_W   if P_heat_W   is not None else HELION_P_HEAT_W
    _pw_s = HELION_PULSE_WIDTH_S

    # ── 3G.1: Averaged per-pulse rates via evaluate_pulse (3F.1) ─────────────
    # Called ONCE at initial (undegraded) conditions.
    # The plasma inventory for a single pulse (from fill=1 × n_ref × V).
    base_inputs: dict[str, Any] = {
        "T_pre_keV":    HELION_T_PRE_KEV,
        "T_post_keV":   _T,
        "pulse_width_s": _pw_s,
        "P_heat_W":     _Ph,
        "eta_direct":   eta_direct,
        # No N_D / N_He3 → single_pulse uses fill-based defaults (fresh plasma each pulse)
    }
    pp0   = evaluate_pulse(base_inputs)
    sol0  = pp0["sol"]
    kpis0 = pp0["kpis"]

    # Undegraded (dpa=0) per-pulse bulk rates (Eqs II.2.1, II.2.3, II.2.6)
    base_rates = _pulse_rates_at(base_inputs, _r_hz)
    N_n_pp = base_rates["N_n_pp"]    # baseline D-D neutrons per pulse (for fluence)

    per_pulse_rates = {
        "r_dN_D_bulk":   base_rates["r_dN_D_bulk"],
        "r_dN_He3_bulk": base_rates["r_dN_He3_bulk"],
        "r_N_T_prod":    base_rates["r_N_T_prod"],
        "dpa_rate_s":    base_rates["dpa_rate_s"],
    }

    # ── 3G.2 (audit finding 3): Eq II.2.7 degradation-feedback rate grid ──────
    # As dpa accumulates, Z_eff rises and τ_E falls → the burn cools → fuel, tritium
    # and dpa rates all drift down. Tabulate the per-pulse rates on a dpa grid
    # (cheap — the 3F cache makes these a handful of solves) and hand the table to
    # the lifetime ODE, which interpolates at the running dpa. The grid spans
    # [0, dpa_max] where dpa_max is the undegraded linear bound (degradation only
    # lowers the true value, so the grid always covers the realised dpa range).
    total_time_s = sim_years * _S_PER_YEAR
    dpa_max = base_rates["dpa_rate_s"] * total_time_s
    if dpa_max > 1e-12:
        dpa_grid      = np.linspace(0.0, dpa_max, _DPA_GRID_N)
        r_D_grid      = np.empty(_DPA_GRID_N)
        r_He3_grid    = np.empty(_DPA_GRID_N)
        r_T_grid      = np.empty(_DPA_GRID_N)
        dpa_rate_grid = np.empty(_DPA_GRID_N)
        for i, d in enumerate(dpa_grid):
            rg = _pulse_rates_at(
                base_inputs, _r_hz,
                Z_eff=materials.effective_z_eff(d),
                tau_E_s=materials.confinement_time(d),
            )
            r_D_grid[i]      = rg["r_dN_D_bulk"]
            r_He3_grid[i]    = rg["r_dN_He3_bulk"]
            r_T_grid[i]      = rg["r_N_T_prod"]
            dpa_rate_grid[i] = rg["dpa_rate_s"]
        per_pulse_rates.update({
            "dpa_grid":           dpa_grid,
            "r_dN_D_bulk_grid":   r_D_grid,
            "r_dN_He3_bulk_grid": r_He3_grid,
            "r_N_T_prod_grid":    r_T_grid,
            "dpa_rate_grid":      dpa_rate_grid,
        })

    # ── 3G.1: Run the 4-state Radau lifetime ODE (no pulse re-runs inside) ───
    lt = _run_lt_ode(
        sim_years=sim_years,
        r_pulse_hz=_r_hz,
        pulse_width_s=_pw_s,
        T_burn_keV=_T,
        eta_direct=eta_direct,
        P_heat_W=_Ph,
        pts_per_day=pts_per_day,
        per_pulse_rates=per_pulse_rates,
    )

    t_days  = lt["t_days"]
    t_years = lt["t_years"]
    N_D_arr  = lt["N_D"]
    N_He3_arr = lt["N_He3"]
    N_T_arr  = lt["N_T"]
    dpa_arr  = lt["dpa"]
    n_pts    = len(t_days)

    # ── 3G.2: Degraded parameters at each output point (Eqs II.2.7a-b) ───────
    Z_eff_arr = np.array([materials.effective_z_eff(d) for d in dpa_arr])
    tau_E_arr = np.array([materials.confinement_time(d) for d in dpa_arr])

    # ── 3G.4: Q drift — re-evaluate pulse with degraded Z_eff, τ_E ────────────
    # Uses 3F.1 cache: nearly all calls are cache hits (Z_eff/τ_E change very slowly).
    Q_wall_arr    = np.zeros(n_pts)
    P_elec_MW_arr = np.zeros(n_pts)
    P_gross_MW_arr = np.zeros(n_pts)

    for i, (z, tau) in enumerate(zip(Z_eff_arr, tau_E_arr)):
        deg_inputs = {**base_inputs, "Z_eff": z, "tau_E_s": tau}
        pp_i   = evaluate_pulse(deg_inputs)
        k_i    = pp_i["kpis"]
        E_elec = k_i["E_elec_J"]
        E_heat = k_i["E_heat_J"]
        Q_wall_arr[i]     = k_i["Q_wall"]
        P_elec_MW_arr[i]  = (E_elec - E_heat) * _r_hz / 1e6   # net [MW]
        P_gross_MW_arr[i] = E_elec             * _r_hz / 1e6   # gross [MW]

    # ── 3G.3: Cumulative He-3 consumed from bulk [mg] ────────────────────────
    # Bulk reserve at t=0 is HELION_N_HE3_INIT; residual tracked by ODE.
    from helion.config import HELION_N_HE3_INIT
    N_He3_consumed_arr = np.maximum(HELION_N_HE3_INIT - N_He3_arr, 0.0)  # [atoms]
    he3_consumed_mg_arr = (
        N_He3_consumed_arr * M_HE3_G_PER_MOL / N_AVOGADRO * 1e3  # atoms → mg
    )
    he3_rate_g_per_s = base_rates["r_dN_He3_bulk"] * M_HE3_G_PER_MOL / N_AVOGADRO  # [g/s] (initial)

    # ── 3G.3: Cumulative neutron yield and fluence ────────────────────────────
    import math as _math
    from helion.config import R_WALL_CM as _R_WALL_CM
    total_time_s        = sim_years * _S_PER_YEAR
    N_neutrons_lifetime = float(_r_hz * N_n_pp * total_time_s)   # total D-D n yield
    _wall_area_cm2      = 4.0 * _math.pi * _R_WALL_CM ** 2       # [cm²]
    fluence_n_cm2       = N_neutrons_lifetime / _wall_area_cm2    # [n/cm²]

    # ── 3G.2: Component cycle accumulation ───────────────────────────────────
    total_pulses = _r_hz * total_time_s
    comp_fracs   = materials.component_cycle_fractions(total_pulses)
    component_life_pct = min(comp_fracs.values()) * 100.0

    # ── 3G.4: Capacity factor ─────────────────────────────────────────────────
    # CF = mean delivered power (when positive) / initial rated power
    P_rated_MW = P_elec_MW_arr[0]
    P_positive = np.maximum(P_elec_MW_arr, 0.0)
    E_net_J    = float(np.trapezoid(P_positive * 1e6, t_days * 86400.0))   # [J]
    E_net_GJ   = E_net_J / 1e9
    if P_rated_MW > 0.0:
        CF = E_net_J / (P_rated_MW * 1e6 * total_time_s)
        CF = max(0.0, min(1.0, CF))
    else:
        CF = 0.0   # net consumer → no capacity factor

    # ── 3G.4: LCOE ───────────────────────────────────────────────────────────
    # Capital recovery factor over PLANT_LIFE_YR at DISCOUNT_RATE
    d   = DISCOUNT_RATE
    n   = PLANT_LIFE_YR
    CRF = d * (1.0 + d) ** n / ((1.0 + d) ** n - 1.0)

    annual_capital_USD   = CAPITAL_COST_USD * CRF
    annual_he3_USD       = he3_rate_g_per_s * _S_PER_YEAR * HE3_COST_USD_PER_G
    annual_total_USD     = annual_capital_USD + FIXED_OM_USD_PER_YR + annual_he3_USD

    annual_energy_MWh    = E_net_GJ * 277.778   # GJ → MWh (1 GJ = 1000/3.6 MWh)
    if annual_energy_MWh > 0.0:
        LCOE_USD_MWh = annual_total_USD / annual_energy_MWh
    else:
        LCOE_USD_MWh = float("inf")   # net consumer → undefined LCOE

    return {
        # Time axes
        "t_days":              t_days,
        "t_years":             t_years,
        # ODE state arrays
        "N_D":                 N_D_arr,
        "N_He3":               N_He3_arr,
        "N_T_arr":             N_T_arr,
        "dpa":                 dpa_arr,
        # 3G.2: Degraded confinement (Eqs II.2.7)
        "Z_eff_arr":           Z_eff_arr,
        "tau_E_arr":           tau_E_arr,
        "fluence_n_cm2":       fluence_n_cm2,
        "total_pulses":        total_pulses,
        "component_life_pct":  component_life_pct,
        "comp_fracs":          comp_fracs,
        # 3G.3: Tritium and He-3 (Eqs II.2.2–II.2.3)
        "he3_consumed_mg_arr": he3_consumed_mg_arr,
        "he3_consumed_mg":     float(he3_consumed_mg_arr[-1]),
        "he3_rate_g_per_s":    he3_rate_g_per_s,
        "N_neutrons_lifetime": N_neutrons_lifetime,
        # 3G.4: Power and economics (Eqs II.2.4–II.2.5)
        "Q_wall_arr":          Q_wall_arr,
        "P_elec_MW_arr":       P_elec_MW_arr,
        "P_gross_MW_arr":      P_gross_MW_arr,
        "E_net_GJ":            E_net_GJ,
        "CF":                  CF,
        "LCOE_USD_MWh":        LCOE_USD_MWh,
        # Scalar scalars from initial conditions (for KPI table)
        "Q_wall_initial":      float(Q_wall_arr[0]),
        "Q_wall_final":        float(Q_wall_arr[-1]),
        "P_elec_initial_MW":   float(P_elec_MW_arr[0]),
        "P_elec_final_MW":     float(P_elec_MW_arr[-1]),
        "dpa_final":           float(dpa_arr[-1]),
        "Z_eff_initial":       float(Z_eff_arr[0]),
        "Z_eff_final":         float(Z_eff_arr[-1]),
        # Echo of run parameters
        "r_pulse_hz":          _r_hz,
        "T_burn_keV":          _T,
        "eta_direct":          eta_direct,
        "sim_years":           sim_years,
        "per_pulse_rates":     per_pulse_rates,
        # First-pulse KPIs for the single-pulse rows of the Lifetime table
        "first_pulse_kpis":    kpis0,
        "first_pulse_params":  pp0["params"],
    }
