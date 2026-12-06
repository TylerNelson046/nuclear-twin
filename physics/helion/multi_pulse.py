"""N-pulse accumulation — Mode B (FaithfulHelionSpec.md §2b Step 9).

Runs N identical single pulses (fresh plasma each cycle), accumulates energy
and capacitor cycle count.  Per [H-15], N_pulses equals the capacitor cycle
count and is the real pulsed-system lifetime limiter.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

import config as cfg
from physics.helion.gain import CycleEnergyBudget, compute_cycle_energy_budget
from physics.helion.single_pulse import (
    ParticleInventory,
    PulseSchedule,
    initial_state,
    plasma_volume,
    run_single_pulse,
    unpack,
)
from physics.helion.state import IDX_E_FUS_CUM, IDX_N_N_CUM, IDX_N_T_CUM


@dataclass(frozen=True)
class SinglePulseMetrics:
    """Per-pulse scalar outputs for accumulation [H-15]."""

    E_fus: float
    E_recovered: float
    E_cap: float
    Q_sci: float
    Q_eng: float
    N_neutrons: float
    N_tritium: float
    W_in: float
    W_exp: float


@dataclass
class MultiPulseResult:
    """Mode B N-pulse run bundle."""

    n_pulses: int
    f_rep: float
    per_pulse: tuple[SinglePulseMetrics, ...]
    E_fus_total: float
    E_recovered_total: float
    W_in_total: float
    E_cap_total: float
    N_neutrons_total: float
    N_tritium_total: float
    capacitor_cycles: int
    capacitor_life_fraction: float
    total_time_s: float
    mean_Q_eng: float
    mean_Q_sci: float
    lifetime_limiter: str = "capacitor_cycles"


@dataclass(frozen=True)
class Step9GateResult:
    """Step 9 gate verdict — N=1 vs N×single scaling [H-15]/[H-14]."""

    passed: bool
    report: str
    single: SinglePulseMetrics
    multi_n1: MultiPulseResult
    multi_n10: MultiPulseResult


def _metrics_from_budget(budget: CycleEnergyBudget, y_end: NDArray[np.float64]) -> SinglePulseMetrics:
    """Extract per-pulse scalars from cycle budget and final state."""
    return SinglePulseMetrics(
        E_fus=budget.stages.E_fus_total,
        E_recovered=budget.E_recovered,
        E_cap=budget.E_cap,
        Q_sci=budget.Q_sci,
        Q_eng=budget.Q_eng,
        N_neutrons=float(y_end[IDX_N_N_CUM]),
        N_tritium=float(y_end[IDX_N_T_CUM]),
        W_in=budget.stages.W_in,
        W_exp=budget.stages.W_exp,
    )


def run_single_pulse_metrics(
    y0: NDArray[np.float64],
    schedule: PulseSchedule,
    *,
    n_points: int = 300,
    E_cap: float | None = None,
    eta_DEC: float | None = None,
) -> tuple[SinglePulseMetrics, NDArray[np.float64]]:
    """Run one pulse and return scalar metrics plus final state vector."""
    sol = run_single_pulse(y0, schedule, n_points=n_points)
    # [H-11] budget on the effective (τ_E-clamped) schedule the integrator used, so the
    # phase map matches the trajectory (a stale raw schedule mis-accounts the burn window).
    budget = compute_cycle_energy_budget(sol, sol.schedule, y0=y0, E_cap=E_cap, eta_DEC=eta_DEC)
    y_end = sol.y[:, -1]
    return _metrics_from_budget(budget, y_end), y_end


def run_n_pulses(
    n_pulses: int,
    f_rep: float,
    y0: NDArray[np.float64],
    schedule: PulseSchedule,
    *,
    n_points: int = 300,
    E_cap: float | None = None,
    eta_DEC: float | None = None,
) -> MultiPulseResult:
    """[H-15] Run N identical single pulses and accumulate energy / cycles.

    Each pulse loads fresh plasma from ``y0`` (independent cycles).  The
    capacitor cycle count equals ``n_pulses`` and is surfaced as the lifetime
    limiter against ``HELION_CAP_CYCLES_RATED``.

    Args:
        n_pulses: number of pulses (= capacitor cycles) [—]
        f_rep:    repetition rate [Hz]
        y0:       §2a initial state (reused each pulse)
        schedule: B_w(t) driver
        n_points: output samples per pulse integration
        E_cap:    capacitor energy/pulse [J]; defaults to config
        eta_DEC:  direct conversion efficiency [—]; defaults to config
    Returns:
        MultiPulseResult with accumulated totals and per-pulse ledger
    """
    if n_pulses < 1:
        raise ValueError("n_pulses must be ≥ 1")
    if f_rep <= 0.0:
        raise ValueError("f_rep must be positive")

    per_pulse: list[SinglePulseMetrics] = []
    for _ in range(n_pulses):
        metrics, _ = run_single_pulse_metrics(
            y0, schedule, n_points=n_points, E_cap=E_cap, eta_DEC=eta_DEC,
        )
        per_pulse.append(metrics)

    E_fus_total = sum(m.E_fus for m in per_pulse)
    E_recovered_total = sum(m.E_recovered for m in per_pulse)
    W_in_total = sum(m.W_in for m in per_pulse)
    E_cap_total = sum(m.E_cap for m in per_pulse)
    N_neutrons_total = sum(m.N_neutrons for m in per_pulse)
    N_tritium_total = sum(m.N_tritium for m in per_pulse)

    q_eng_vals = [m.Q_eng for m in per_pulse if np.isfinite(m.Q_eng)]
    q_sci_vals = [m.Q_sci for m in per_pulse if np.isfinite(m.Q_sci)]
    mean_Q_eng = float(np.mean(q_eng_vals)) if q_eng_vals else float("nan")
    mean_Q_sci = float(np.mean(q_sci_vals)) if q_sci_vals else float("nan")

    cap_cycles = int(n_pulses)
    cap_life_frac = cap_cycles / cfg.HELION_CAP_CYCLES_RATED

    return MultiPulseResult(
        n_pulses=n_pulses,
        f_rep=f_rep,
        per_pulse=tuple(per_pulse),
        E_fus_total=E_fus_total,
        E_recovered_total=E_recovered_total,
        W_in_total=W_in_total,
        E_cap_total=E_cap_total,
        N_neutrons_total=N_neutrons_total,
        N_tritium_total=N_tritium_total,
        capacitor_cycles=cap_cycles,
        capacitor_life_fraction=cap_life_frac,
        total_time_s=n_pulses / f_rep,
        mean_Q_eng=mean_Q_eng,
        mean_Q_sci=mean_Q_sci,
    )


# Step 9 gate tolerance — identical fresh-plasma cycles should scale linearly.
_STEP9_REL_TOL = 1e-4


def _rel_close(a: float, b: float, *, rel_tol: float = _STEP9_REL_TOL) -> bool:
    """True when |a − b| / max(|b|, 1) ≤ rel_tol."""
    scale = max(abs(b), 1.0)
    return abs(a - b) / scale <= rel_tol


def check_step9_gate(
    y0: NDArray[np.float64],
    schedule: PulseSchedule,
    *,
    n_points: int = 300,
    n_train: int = 10,
    f_rep: float = 1.0,
    rel_tol: float = _STEP9_REL_TOL,
) -> Step9GateResult:
    """[H-15]/[H-14] Step 9 gate — N=1 vs N×single scaling for Mode B.

    Verifies:
      • N=1 train totals match single-pulse metrics
      • N-train totals equal N × single-pulse (E_fus, neutrons, tritium, W_in, E_recovered)
      • Per-cycle Q_eng equals single-pulse Q_eng
      • Capacitor cycle count = N_pulses (lifetime limiter)
    """
    single, _ = run_single_pulse_metrics(y0, schedule, n_points=n_points)
    multi_n1 = run_n_pulses(1, f_rep, y0, schedule, n_points=n_points)
    multi_n10 = run_n_pulses(n_train, f_rep, y0, schedule, n_points=n_points)

    n = float(n_train)
    checks: list[tuple[str, bool, str]] = []

    def _check(label: str, actual: float, expected: float) -> None:
        ok = _rel_close(actual, expected, rel_tol=rel_tol)
        checks.append((label, ok, f"{actual:.6e} vs {expected:.6e}"))

    # N=1 ≡ single pulse
    m1 = multi_n1.per_pulse[0]
    _check("N=1 E_fus", m1.E_fus, single.E_fus)
    _check("N=1 N_neutrons [H-14]", m1.N_neutrons, single.N_neutrons)
    _check("N=1 N_tritium [H-14]", m1.N_tritium, single.N_tritium)
    _check("N=1 W_in [H-15]", m1.W_in, single.W_in)
    _check("N=1 E_recovered [H-15]", m1.E_recovered, single.E_recovered)
    _check("N=1 Q_eng [H-15]", m1.Q_eng, single.Q_eng)

    # N-train = N × single
    _check(f"N={n_train} E_fus_total", multi_n10.E_fus_total, n * single.E_fus)
    _check(f"N={n_train} N_neutrons_total", multi_n10.N_neutrons_total, n * single.N_neutrons)
    _check(f"N={n_train} N_tritium_total", multi_n10.N_tritium_total, n * single.N_tritium)
    _check(f"N={n_train} W_in_total", multi_n10.W_in_total, n * single.W_in)
    _check(f"N={n_train} E_recovered_total", multi_n10.E_recovered_total, n * single.E_recovered)

    q_eng_ok = all(
        _rel_close(m.Q_eng, single.Q_eng, rel_tol=rel_tol)
        for m in multi_n10.per_pulse
    )
    checks.append((f"N={n_train} per-cycle Q_eng", q_eng_ok, f"mean={multi_n10.mean_Q_eng:.6f}"))

    cap_ok = (
        multi_n10.capacitor_cycles == n_train
        and multi_n10.lifetime_limiter == "capacitor_cycles"
    )
    checks.append((
        f"N={n_train} capacitor_cycles = N_pulses [H-15]",
        cap_ok,
        f"{multi_n10.capacitor_cycles}",
    ))

    passed = all(ok for _, ok, _ in checks)
    report = format_step9_gate_report(
        single, multi_n1, multi_n10, checks, passed, n_train=n_train, rel_tol=rel_tol,
    )
    return Step9GateResult(
        passed=passed,
        report=report,
        single=single,
        multi_n1=multi_n1,
        multi_n10=multi_n10,
    )


def format_step9_gate_report(
    single: SinglePulseMetrics,
    multi_n1: MultiPulseResult,
    multi_n10: MultiPulseResult,
    checks: list[tuple[str, bool, str]],
    passed: bool,
    *,
    n_train: int = 10,
    rel_tol: float = _STEP9_REL_TOL,
) -> str:
    """Human-readable Step 9 gate comparison (N=1 vs N=10)."""
    m1 = multi_n1.per_pulse[0]
    lines = [
        "=== Step 9 GATE — Mode B N-pulse accumulation [H-15]/[H-14] ===",
        f"Tolerance: relative ≤ {rel_tol:.0e}",
        "",
        "--- Single-pulse reference (fresh plasma, y0 cumulatives = 0) ---",
        f"  E_fus       = {single.E_fus:.6e} J",
        f"  N_neutrons  = {single.N_neutrons:.6e}  [H-14]",
        f"  N_tritium   = {single.N_tritium:.6e}  [H-14]",
        f"  W_in        = {single.W_in:.6e} J  [H-15]",
        f"  E_recovered = {single.E_recovered:.6e} J  [H-15]",
        f"  Q_eng       = {single.Q_eng:.6f}  [H-15]",
        "",
        "--- N=1 train ---",
        f"  E_fus_total       = {multi_n1.E_fus_total:.6e} J",
        f"  N_neutrons_total  = {multi_n1.N_neutrons_total:.6e}",
        f"  N_tritium_total   = {multi_n1.N_tritium_total:.6e}",
        f"  W_in_total        = {multi_n1.W_in_total:.6e} J",
        f"  E_recovered_total = {multi_n1.E_recovered_total:.6e} J",
        f"  Q_eng (pulse 1)   = {m1.Q_eng:.6f}",
        f"  capacitor_cycles  = {multi_n1.capacitor_cycles}",
        "",
        f"--- N={n_train} train (expect {n_train}× single) ---",
        f"  E_fus_total       = {multi_n10.E_fus_total:.6e} J  (expect {n_train * single.E_fus:.6e})",
        f"  N_neutrons_total  = {multi_n10.N_neutrons_total:.6e}",
        f"  N_tritium_total   = {multi_n10.N_tritium_total:.6e}",
        f"  W_in_total        = {multi_n10.W_in_total:.6e} J",
        f"  E_recovered_total = {multi_n10.E_recovered_total:.6e} J",
        f"  mean Q_eng        = {multi_n10.mean_Q_eng:.6f}  (expect {single.Q_eng:.6f})",
        f"  capacitor_cycles  = {multi_n10.capacitor_cycles}  [H-15 lifetime limiter]",
        "",
        "--- Checks ---",
    ]
    for label, ok, detail in checks:
        lines.append(f"  {'PASS' if ok else 'FAIL'}  {label}: {detail}")
    lines.append("")
    lines.append(f"VERDICT: {'PASS' if passed else 'FAIL'}")
    return "\n".join(lines)


def per_pulse_bulk_depletion(
    y0: NDArray[np.float64],
    y_end: NDArray[np.float64],
    f_rep: float,
    *,
    sol_t: NDArray[np.float64] | None = None,
    sol_y: NDArray[np.float64] | None = None,
    schedule: PulseSchedule | None = None,
) -> dict[str, float]:
    """Quasi-static per-pulse bulk fuel rates for Mode C [H-14].

    Converts in-plasma inventory deltas from one pulse into machine-bulk
    depletion / production rates scaled by ``f_rep``.

    ``r_N_He3_bred`` integrates the DDn→³He channel [H-14] over the pulse;
    when ``sol_t``/``sol_y``/``schedule`` are omitted, falls back to zero.

    Args:
        y0:    initial §2a state
        y_end: final §2a state after one pulse
        f_rep: repetition rate [Hz]
        sol_t: optional pulse time grid for bred-³He integration
        sol_y: optional pulse state history
        schedule: optional B_w driver for bred-³He integration
    Returns:
        dict with r_dN_D, r_dN_He3, r_N_He3_bred, r_N_T_prod, r_N_n, r_E_fus [1/s]
    """
    st0 = unpack(y0)
    stf = unpack(y_end)
    V0 = plasma_volume(st0["r_s"], st0["l_s"])
    N_D0 = st0["n_D"] * V0
    N_He3_0 = st0["n_He3"] * V0
    Vf = plasma_volume(stf["r_s"], stf["l_s"])
    N_Df = stf["n_D"] * Vf
    N_He3_f = stf["n_He3"] * Vf

    dN_D = max(N_D0 - N_Df, 0.0)
    dN_He3 = max(N_He3_0 - N_He3_f, 0.0)
    N_T_prod = max(stf["N_T_cum"] - st0["N_T_cum"], 0.0)
    N_n = max(stf["N_n_cum"] - st0["N_n_cum"], 0.0)
    E_fus = max(stf["E_fus_cum"] - st0["E_fus_cum"], 0.0)
    # [H-14] DDn channel: one bred ³He per DD(d,n)³He neutron (Mode B uses same cumulatives)
    N_He3_bred = N_n

    dN_D_burn = dN_D
    dN_He3 = max(N_He3_0 - N_He3_f, 0.0)
    N_T_dt_burn = 0.0
    if sol_t is not None and sol_y is not None and schedule is not None:
        from physics.helion.fusion_power import _branch_rate_densities

        dN_D_int = 0.0
        dN_He3_int = 0.0
        N_T_dt_int = 0.0
        for k in range(len(sol_t) - 1):
            dt = float(sol_t[k + 1] - sol_t[k])
            st = unpack(sol_y[:, k])
            V = plasma_volume(st["r_s"], st["l_s"])
            R_DHe3, R_DDn, R_DDp, R_DT = _branch_rate_densities(
                st["n_D"], st["n_He3"], st["n_T"], st["T_i"],
            )
            dN_D_int += (R_DHe3 + 2.0 * R_DDn + 2.0 * R_DDp + R_DT) * V * dt
            dN_He3_int += (R_DDn - R_DHe3) * V * dt
            N_T_dt_int += R_DT * V * dt

        dN_D_burn = dN_D_int
        dN_He3 = max(dN_He3_int, 0.0)
        N_T_dt_burn = N_T_dt_int

    return {
        "r_dN_D": f_rep * dN_D_burn,
        "r_dN_He3": f_rep * dN_He3,
        "r_N_He3_bred": f_rep * N_He3_bred,
        "r_N_T_prod": f_rep * N_T_prod,
        "r_N_T_dt_burn": f_rep * N_T_dt_burn,
        "r_N_n": f_rep * N_n,
        "r_E_fus": f_rep * E_fus,
    }


def build_nominal_y0(
    B_w_0: float = cfg.HELION_B_W_0,
    r_s_0: float = cfg.HELION_R_S_0,
    elongation: float = cfg.HELION_ELONGATION,
    v_merge: float = cfg.HELION_V_MERGE_NOMINAL,
    f_merge: float = cfg.HELION_F_MERGE_NOMINAL,
    fill_density: float = cfg.HELION_FILL_DENSITY_NOMINAL,
) -> NDArray[np.float64]:
    """Convenience wrapper for nominal §2a initial state."""
    return initial_state(
        B_w_0=B_w_0,
        r_s_0=r_s_0,
        elongation=elongation,
        v_merge=v_merge,
        f_merge=f_merge,
        fill_density=fill_density,
    )
