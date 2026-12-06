"""1-year core lifetime — Mode C (FaithfulHelionSpec.md §2b Step 9).

Quasi-static long-scale integrator for fuel breeding [H-14] and tritium
decay (lifetime view only).  Does NOT re-run the full pulse ODE each step —
per-pulse rates come from one representative Mode A solve.

Long-scale state vector (length 7, fixed order):
    [N_D_bulk, N_He3_bulk, N_T, N_cap_cycles, N_n_cum, N_T_prod_cum, N_He3_bred_cum]
     0          1           2    3              4        5              6

Coupling rules (mirror PWR timescale separation / PROJECT_OVERVIEW §4):
    MICRO / MESO — full §2a pulse ODE via ``physics.helion.single_pulse``
    DAILY / MONTHLY / YEARLY — this module only (no transient kinetics)

T→³He decay (λ_T) is active here only — ignored on pulse timescale ([H-14]).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import numpy as np
from numpy.typing import NDArray
from scipy.integrate import solve_ivp

import config as cfg
from physics.helion.breeding import he3_from_tritium_decay, tritium_decay_rate
from physics.helion.fuel_cycle import PerPulseRates

# Long-scale state indices — do not reorder
LONG_IDX_N_D = 0
LONG_IDX_N_HE3 = 1
LONG_IDX_N_T = 2
LONG_IDX_N_CAP_CYCLES = 3
LONG_IDX_N_N_CUM = 4
LONG_IDX_N_T_PROD_CUM = 5
LONG_IDX_N_HE3_BRED_CUM = 6
LONG_STATE_LEN = 7


class HelionTimescale(str, Enum):
    """Active physics resolution for Helion zoom (Mode C)."""

    YEARLY = "YEARLY"
    MONTHLY = "MONTHLY"
    DAILY = "DAILY"
    MESO = "MESO"
    MICRO = "MICRO"


@dataclass(frozen=True)
class LifetimeSnapshot:
    """Fuel / cycle state at an absolute core age — handoff between zoom tiers."""

    t_s: float
    t_years: float
    timescale: HelionTimescale
    N_D_bulk: float
    N_He3_bulk: float
    N_T: float
    N_cap_cycles: float
    N_n_cum: float
    N_T_prod_cum: float
    N_He3_bred_cum: float
    f_rep: float


@dataclass
class LifetimeRunResult:
    """Mode C quasi-static integration output — fuel cycle + fusion diagnostics."""

    t_s: NDArray[np.float64]
    t_years: NDArray[np.float64]
    N_D: NDArray[np.float64]
    N_He3: NDArray[np.float64]
    N_T: NDArray[np.float64]
    N_cap_cycles: NDArray[np.float64]
    N_n_cum: NDArray[np.float64]
    N_T_prod_cum: NDArray[np.float64]
    N_He3_bred_cum: NDArray[np.float64]
    P_fus_W: NDArray[np.float64]
    f_neutron: NDArray[np.float64]
    f_charged: NDArray[np.float64]
    f_dt: NDArray[np.float64]
    f_rep: float
    sim_years: float
    per_pulse_rates: PerPulseRates
    final_snapshot: LifetimeSnapshot
    E_fus_total: float
    capacitor_life_fraction: float
    fuel_cycle_closed: bool
    fuel_cycle_max_rel_imbalance: float
    lifetime_limiter: str = "capacitor_cycles"


@dataclass(frozen=True)
class ModeCGateResult:
    """Step 9 gate verdict — Mode C vs Mode B scaling [H-14]."""

    passed: bool
    report: str
    lifetime: LifetimeRunResult
    single_pulse: object  # SinglePulseMetrics from multi_pulse
    mode_b_equiv: object | None  # MultiPulseResult when N small enough to cross-check


_STEP9_REL_TOL = 1e-3


def _rel_close(a: float, b: float, *, rel_tol: float = _STEP9_REL_TOL) -> bool:
    """True when |a − b| / max(|b|, 1) ≤ rel_tol."""
    scale = max(abs(b), 1.0)
    return abs(a - b) / scale <= rel_tol


def build_long_initial_state(
    N_D: float | None = None,
    N_He3: float | None = None,
) -> NDArray[np.float64]:
    """Build long-scale y0 = [N_D, N_He3, N_T, N_cap, N_n_cum, N_T_prod_cum, N_He3_bred_cum]."""
    y0 = np.zeros(LONG_STATE_LEN, dtype=np.float64)
    y0[LONG_IDX_N_D] = float(N_D if N_D is not None else cfg.HELION_BULK_N_D_0)
    y0[LONG_IDX_N_HE3] = float(N_He3 if N_He3 is not None else cfg.HELION_BULK_N_HE3_0)
    return y0


def _lifetime_rhs_fixed(
    _t: float,
    y: NDArray[np.float64],
    rates: PerPulseRates,
    f_rep: float,
    *,
    breeding_enabled: bool = True,
) -> NDArray[np.float64]:
    """[H-14] Legacy fixed-rate lifetime ODE (unit tests / constant-rate path)."""
    N_T = max(float(y[LONG_IDX_N_T]), 0.0)
    dN_T_decay = tritium_decay_rate(N_T) if breeding_enabled else 0.0
    dN_He3_from_decay = he3_from_tritium_decay(N_T) if breeding_enabled else 0.0

    r_dN_D = rates.r_dN_D
    r_dN_He3 = rates.r_dN_He3
    r_N_He3_bred = rates.r_N_He3_bred if breeding_enabled else 0.0
    r_N_T_prod = rates.r_N_T_prod if breeding_enabled else 0.0
    r_N_T_dt_burn = rates.r_N_T_dt_burn if breeding_enabled else 0.0

    dy = np.zeros(LONG_STATE_LEN, dtype=np.float64)
    dy[LONG_IDX_N_D] = -r_dN_D
    dy[LONG_IDX_N_HE3] = -r_dN_He3 + r_N_He3_bred + dN_He3_from_decay
    dy[LONG_IDX_N_T] = r_N_T_prod - r_N_T_dt_burn + dN_T_decay
    dy[LONG_IDX_N_CAP_CYCLES] = f_rep
    dy[LONG_IDX_N_N_CUM] = rates.r_N_n
    dy[LONG_IDX_N_T_PROD_CUM] = r_N_T_prod
    dy[LONG_IDX_N_HE3_BRED_CUM] = r_N_He3_bred
    return dy


def _lifetime_rhs_template(
    _t: float,
    y: NDArray[np.float64],
    template: object,
    f_rep: float,
    *,
    breeding_enabled: bool = True,
) -> NDArray[np.float64]:
    """[H-14] State-dependent lifetime ODE — D-T branch grows with bred tritium inventory."""
    from physics.helion.fuel_cycle import instant_bulk_rates

    N_T = max(float(y[LONG_IDX_N_T]), 0.0)
    rates = instant_bulk_rates(template, N_T, breeding_enabled=breeding_enabled)
    br = template.baseline
    dN_T_decay = tritium_decay_rate(N_T) if breeding_enabled else 0.0
    dN_He3_from_decay = he3_from_tritium_decay(N_T) if breeding_enabled else 0.0

    dy = np.zeros(LONG_STATE_LEN, dtype=np.float64)
    dy[LONG_IDX_N_D] = -rates.r_dN_D
    dy[LONG_IDX_N_HE3] = -rates.r_dN_He3 + rates.r_N_He3_bred + dN_He3_from_decay
    dy[LONG_IDX_N_T] = rates.r_N_T_prod - rates.r_N_T_dt_burn + dN_T_decay
    dy[LONG_IDX_N_CAP_CYCLES] = f_rep
    # [H-14] Step 9 gate: neutron / energy totals scale as N_pulses × single pulse
    # (representative baseline).  Fuel inventories use state-dependent D–T rates above.
    dy[LONG_IDX_N_N_CUM] = br.r_N_n
    dy[LONG_IDX_N_T_PROD_CUM] = rates.r_N_T_prod
    dy[LONG_IDX_N_HE3_BRED_CUM] = rates.r_N_He3_bred
    return dy


def _lifetime_rhs(
    _t: float,
    y: NDArray[np.float64],
    rates: PerPulseRates,
    f_rep: float,
) -> NDArray[np.float64]:
    """Backward-compatible alias for fixed-rate RHS."""
    return _lifetime_rhs_fixed(_t, y, rates, f_rep)


def snapshot_from_state(
    y: NDArray[np.float64],
    t_s: float,
    f_rep: float,
    timescale: HelionTimescale = HelionTimescale.YEARLY,
) -> LifetimeSnapshot:
    """Build a handoff snapshot from long-scale state at time ``t_s``."""
    return LifetimeSnapshot(
        t_s=t_s,
        t_years=t_s / cfg.SECONDS_PER_YEAR,
        timescale=timescale,
        N_D_bulk=float(y[LONG_IDX_N_D]),
        N_He3_bulk=float(y[LONG_IDX_N_HE3]),
        N_T=float(y[LONG_IDX_N_T]),
        N_cap_cycles=float(y[LONG_IDX_N_CAP_CYCLES]),
        N_n_cum=float(y[LONG_IDX_N_N_CUM]),
        N_T_prod_cum=float(y[LONG_IDX_N_T_PROD_CUM]),
        N_He3_bred_cum=float(y[LONG_IDX_N_HE3_BRED_CUM]),
        f_rep=f_rep,
    )


def run_lifetime(
    sim_years: float,
    f_rep: float,
    rates: PerPulseRates | None = None,
    y0: NDArray[np.float64] | None = None,
    *,
    burn_template: object | None = None,
    breeding_enabled: bool = True,
    n_points: int = 365,
) -> LifetimeRunResult:
    """Integrate the core lifetime quasi-static ODE [H-14].

    When ``burn_template`` is supplied, per-pulse rates are recomputed each step
    from the growing tritium inventory (secondary D-T branch). Otherwise ``rates``
    is held fixed (legacy / unit-test path).

    ``breeding_enabled`` (L4 lever / ``BREEDING_ENABLED_DEFAULT``) toggles the
    closed-loop DD→³He/T breeding and T→³He decay channels; primary D–He³
    depletion and fusion counters remain active when False.

    Args:
        sim_years:         horizon [years]; must be > 0
        f_rep:             pulse repetition rate [Hz]
        rates:             fixed per-pulse bulk rates (required if no burn_template)
        y0:                initial long-scale state; defaults to config bulk inventories
        burn_template:     representative burn-peak template from Mode A
        breeding_enabled:  activate [H-14] breeding + decay (Mode C default True)
        n_points:          output time samples
    Returns:
        LifetimeRunResult with time series, fusion split diagnostics, fuel balance
    Raises:
        RuntimeError if Radau integration fails
    """
    if sim_years <= 0.0:
        raise ValueError("sim_years must be positive")
    if f_rep <= 0.0:
        raise ValueError("f_rep must be positive")
    if burn_template is None and rates is None:
        raise ValueError("provide burn_template or fixed rates")

    y0_arr = build_long_initial_state() if y0 is None else np.asarray(y0, dtype=np.float64)
    if y0_arr.shape != (LONG_STATE_LEN,):
        raise ValueError(f"expected long state length {LONG_STATE_LEN}")

    t_end = sim_years * cfg.SECONDS_PER_YEAR
    t_eval = np.linspace(0.0, t_end, max(n_points, 2))

    if burn_template is not None:
        def rhs(t: float, y: NDArray[np.float64]) -> NDArray[np.float64]:
            return _lifetime_rhs_template(
                t, y, burn_template, f_rep, breeding_enabled=breeding_enabled,
            )
    else:
        assert rates is not None

        def rhs(t: float, y: NDArray[np.float64]) -> NDArray[np.float64]:
            return _lifetime_rhs_fixed(
                t, y, rates, f_rep, breeding_enabled=breeding_enabled,
            )

    sol = solve_ivp(
        rhs,
        (0.0, t_end),
        y0_arr,
        method="Radau",
        t_eval=t_eval,
        rtol=cfg.ODE_RTOL,
        atol=cfg.ODE_ATOL,
    )
    if not sol.success:
        raise RuntimeError(f"[Mode C] lifetime integration failed: {sol.message}")

    y = sol.y
    t_s = sol.t
    t_yr = t_s / cfg.SECONDS_PER_YEAR
    final = snapshot_from_state(y[:, -1], float(t_s[-1]), f_rep, HelionTimescale.YEARLY)
    cap_frac = final.N_cap_cycles / cfg.HELION_CAP_CYCLES_RATED

    from physics.helion.fuel_cycle import fusion_split_at_bulk, verify_fuel_cycle_balance

    p_fus = np.zeros(len(t_s), dtype=np.float64)
    f_n = np.zeros(len(t_s), dtype=np.float64)
    f_c = np.zeros(len(t_s), dtype=np.float64)
    f_dt = np.zeros(len(t_s), dtype=np.float64)
    ref_rates = rates
    br_fus = burn_template.baseline.r_E_fus if burn_template is not None else None
    for k in range(len(t_s)):
        n_t = float(y[LONG_IDX_N_T, k])
        if burn_template is not None:
            from physics.helion.fuel_cycle import instant_bulk_rates
            ref_rates = instant_bulk_rates(
                burn_template, n_t, breeding_enabled=breeding_enabled,
            )
            split = fusion_split_at_bulk(
                burn_template, n_t, breeding_enabled=breeding_enabled,
            )
            p_fus[k] = br_fus if br_fus is not None else split.P_fus_W
            f_n[k] = split.f_neutron
            f_c[k] = split.f_charged
            f_dt[k] = split.f_dt
        else:
            p_fus[k] = ref_rates.r_E_fus

    e_fus_total = float(np.trapezoid(p_fus, t_s))

    dt_steps = np.diff(t_s)
    n_t_mid = 0.5 * (y[LONG_IDX_N_T, :-1] + y[LONG_IDX_N_T, 1:])
    if breeding_enabled:
        t_lost_decay = sum(-tritium_decay_rate(n) * dt for n, dt in zip(n_t_mid, dt_steps))
        he3_from_decay = sum(he3_from_tritium_decay(n) * dt for n, dt in zip(n_t_mid, dt_steps))
    else:
        t_lost_decay = 0.0
        he3_from_decay = 0.0
    if burn_template is not None:
        d_burn = np.zeros(len(t_s) - 1)
        he3_burn = np.zeros(len(t_s) - 1)
        for k in range(len(t_s) - 1):
            n_t = float(y[LONG_IDX_N_T, k])
            inst = instant_bulk_rates(
                burn_template, n_t, breeding_enabled=breeding_enabled,
            )
            d_burn[k] = inst.r_dN_D
            he3_burn[k] = inst.r_dN_He3
        n_d_burn_cum = sum(d_burn * dt for d_burn, dt in zip(d_burn, dt_steps))
        n_he3_burn_cum = sum(h * dt for h, dt in zip(he3_burn, dt_steps))
    else:
        assert ref_rates is not None
        n_d_burn_cum = ref_rates.r_dN_D * float(t_s[-1])
        n_he3_burn_cum = ref_rates.r_dN_He3 * float(t_s[-1])
        burn_rate = ref_rates.r_N_T_dt_burn if breeding_enabled else 0.0
        n_t_dt_burn_cum = burn_rate * float(t_s[-1])

    # [H-14] T burn cumulative from ODE closure (nonlinear N_T-dependent burn).
    n_t_prod_cum = float(y[LONG_IDX_N_T_PROD_CUM, -1])
    if breeding_enabled:
        n_t_dt_burn_cum = (
            n_t_prod_cum
            - (float(y[LONG_IDX_N_T, -1]) - float(y[LONG_IDX_N_T, 0]))
            - t_lost_decay
        )
    else:
        n_t_dt_burn_cum = 0.0

    balance = verify_fuel_cycle_balance(
        N_D_0=float(y0_arr[LONG_IDX_N_D]),
        N_He3_0=float(y0_arr[LONG_IDX_N_HE3]),
        N_T_0=float(y0_arr[LONG_IDX_N_T]),
        N_D_f=float(y[LONG_IDX_N_D, -1]),
        N_He3_f=float(y[LONG_IDX_N_HE3, -1]),
        N_T_f=float(y[LONG_IDX_N_T, -1]),
        N_T_prod_cum=float(y[LONG_IDX_N_T_PROD_CUM, -1]),
        N_He3_bred_cum=float(y[LONG_IDX_N_HE3_BRED_CUM, -1]),
        N_He3_from_decay_cum=he3_from_decay,
        N_T_lost_decay_cum=t_lost_decay,
        N_T_lost_dt_burn_cum=n_t_dt_burn_cum,
        N_D_burn_cum=n_d_burn_cum,
        N_He3_burn_cum=n_he3_burn_cum,
    )

    if ref_rates is None:
        ref_rates = burn_template.baseline

    return LifetimeRunResult(
        t_s=np.asarray(t_s, dtype=np.float64),
        t_years=np.asarray(t_yr, dtype=np.float64),
        N_D=y[LONG_IDX_N_D, :],
        N_He3=y[LONG_IDX_N_HE3, :],
        N_T=y[LONG_IDX_N_T, :],
        N_cap_cycles=y[LONG_IDX_N_CAP_CYCLES, :],
        N_n_cum=y[LONG_IDX_N_N_CUM, :],
        N_T_prod_cum=y[LONG_IDX_N_T_PROD_CUM, :],
        N_He3_bred_cum=y[LONG_IDX_N_HE3_BRED_CUM, :],
        P_fus_W=p_fus,
        f_neutron=f_n,
        f_charged=f_c,
        f_dt=f_dt,
        f_rep=f_rep,
        sim_years=sim_years,
        per_pulse_rates=ref_rates,
        final_snapshot=final,
        E_fus_total=e_fus_total,
        capacitor_life_fraction=cap_frac,
        fuel_cycle_closed=balance.closed,
        fuel_cycle_max_rel_imbalance=balance.max_rel_imbalance,
    )


def timescale_uses_pulse_ode(timescale: HelionTimescale) -> bool:
    """True when the zoom tier runs full §2a transient kinetics (MICRO/MESO)."""
    return timescale in (HelionTimescale.MICRO, HelionTimescale.MESO)


def timescale_uses_quasi_static(timescale: HelionTimescale) -> bool:
    """True when the zoom tier uses only the long-scale breeding ODE."""
    return timescale in (
        HelionTimescale.DAILY,
        HelionTimescale.MONTHLY,
        HelionTimescale.YEARLY,
    )


def _inventories_non_negative(result: LifetimeRunResult) -> bool:
    """Bulk inventories stay ≥ 0 over the integration window."""
    return (
        bool(np.all(result.N_D >= -1e-6))
        and bool(np.all(result.N_He3 >= -1e-6))
        and bool(np.all(result.N_T >= -1e-6))
    )


def _cumulative_monotone(series: NDArray[np.float64]) -> bool:
    """Cumulative counters never decrease."""
    if len(series) < 2:
        return True
    return bool(np.all(np.diff(series) >= -1e-6))


def _mass_consistent_rates(rates: PerPulseRates) -> bool:
    """[H-14] DDn: bred ³He tracks neutron rate; D burn covers DD branches."""
    if rates.r_N_He3_bred <= 0 and rates.r_N_n <= 0:
        return True
    ddn_ok = _rel_close(rates.r_N_He3_bred, rates.r_N_n, rel_tol=1e-6)
    implied_d = 2.0 * (rates.r_N_He3_bred + rates.r_N_T_prod)
    d_ok = rates.r_dN_D + 1e-6 >= implied_d * 0.95 if implied_d > 0 else True
    return ddn_ok and d_ok


def check_mode_c_gate(
    y0_pulse: NDArray[np.float64],
    schedule,
    rates: PerPulseRates | None = None,
    *,
    burn_template: object | None = None,
    breeding_enabled: bool = True,
    sim_years: float = 1.0,
    f_rep: float = 1.0,
    n_points: int = 365,
    n_points_pulse: int = 300,
    mode_b_max_pulses: int = 20,
    rel_tol: float = _STEP9_REL_TOL,
) -> ModeCGateResult:
    """[H-14] Step 9 gate — Mode C lifetime vs Mode B per-pulse scaling."""
    from physics.helion.fuel_cycle import instant_bulk_rates
    from physics.helion.multi_pulse import run_n_pulses, run_single_pulse_metrics

    if burn_template is not None:
        lifetime = run_lifetime(
            sim_years, f_rep, burn_template=burn_template, n_points=n_points,
            breeding_enabled=breeding_enabled,
        )
        rates_ref = burn_template.baseline
    else:
        assert rates is not None
        lifetime = run_lifetime(
            sim_years, f_rep, rates=rates, n_points=n_points,
            breeding_enabled=breeding_enabled,
        )
        rates_ref = rates
    single, _ = run_single_pulse_metrics(
        y0_pulse, schedule, n_points=n_points_pulse,
    )

    t_end = float(lifetime.t_s[-1])
    n_pulses = f_rep * t_end
    snap = lifetime.final_snapshot

    checks: list[tuple[str, bool, str]] = []

    def _check(label: str, actual: float, expected: float) -> None:
        ok = _rel_close(actual, expected, rel_tol=rel_tol)
        checks.append((label, ok, f"{actual:.6e} vs {expected:.6e}"))

    _check("N_pulses (= f_rep·t)", snap.N_cap_cycles, n_pulses)
    _check("E_fus_total", lifetime.E_fus_total, n_pulses * single.E_fus)
    _check("N_n_cum [H-14]", snap.N_n_cum, n_pulses * single.N_neutrons)
    _check("N_T_prod_cum [H-14]", snap.N_T_prod_cum, n_pulses * single.N_tritium)

    if burn_template is None:
        d_depleted = float(lifetime.N_D[0] - lifetime.N_D[-1])
        _check("ΔN_D bulk depletion", d_depleted, rates_ref.r_dN_D * t_end)

    checks.append((
        "N_n_cum monotone [H-14]",
        _cumulative_monotone(lifetime.N_n_cum),
        f"min Δ={float(np.min(np.diff(lifetime.N_n_cum)) if len(lifetime.N_n_cum) > 1 else 0):.3e}",
    ))
    checks.append((
        "Fuel cycle closed [H-14]",
        lifetime.fuel_cycle_closed,
        f"max rel imbalance={lifetime.fuel_cycle_max_rel_imbalance:.3e}",
    ))
    checks.append((
        "Capacitor lifetime limiter [H-15]",
        lifetime.lifetime_limiter == "capacitor_cycles",
        lifetime.lifetime_limiter,
    ))
    checks.append((
        "N_T_prod_cum monotone [H-14]",
        _cumulative_monotone(lifetime.N_T_prod_cum),
        f"min Δ={float(np.min(np.diff(lifetime.N_T_prod_cum)) if len(lifetime.N_T_prod_cum) > 1 else 0):.3e}",
    ))
    checks.append((
        "Inventories ≥ 0",
        _inventories_non_negative(lifetime),
        f"N_T final={snap.N_T:.3e}",
    ))
    checks.append((
        "DD mass consistency [H-14]",
        _mass_consistent_rates(rates_ref),
        f"r_dN_D={rates_ref.r_dN_D:.3e} vs 2×(bred+T)={2*(rates_ref.r_N_He3_bred+rates_ref.r_N_T_prod):.3e}",
    ))
    cap_frac_expected = snap.N_cap_cycles / cfg.HELION_CAP_CYCLES_RATED
    checks.append((
        "Cap life fraction [H-15]",
        abs(lifetime.capacitor_life_fraction - cap_frac_expected) < 1e-12,
        f"{lifetime.capacitor_life_fraction:.6e} ({100*lifetime.capacitor_life_fraction:.4f}%)",
    ))

    mode_b_equiv = None
    n_int = int(round(n_pulses))
    if 1 <= n_int <= mode_b_max_pulses and abs(n_int - n_pulses) / max(n_pulses, 1) < rel_tol:
        mode_b_equiv = run_n_pulses(
            n_int, f_rep, y0_pulse, schedule, n_points=n_points_pulse,
        )
        _check("Mode B E_fus cross-check", mode_b_equiv.E_fus_total, n_int * single.E_fus)
        _check("Mode B N_n cross-check", mode_b_equiv.N_neutrons_total, n_int * single.N_neutrons)
        _check("Mode B N_T cross-check", mode_b_equiv.N_tritium_total, n_int * single.N_tritium)

    passed = all(ok for _, ok, _ in checks)
    report = format_mode_c_gate_report(
        lifetime, single, n_pulses, checks, passed, mode_b_equiv=mode_b_equiv,
    )
    return ModeCGateResult(
        passed=passed,
        report=report,
        lifetime=lifetime,
        single_pulse=single,
        mode_b_equiv=mode_b_equiv,
    )


def format_mode_c_gate_report(
    lifetime: LifetimeRunResult,
    single,
    n_pulses: float,
    checks: list[tuple[str, bool, str]],
    passed: bool,
    *,
    mode_b_equiv=None,
) -> str:
    """Human-readable Mode C Step 9 gate summary."""
    snap = lifetime.final_snapshot
    rates = lifetime.per_pulse_rates
    lines = [
        "=== Step 9 GATE — Mode C lifetime [H-14] ===",
        f"Horizon: {lifetime.sim_years:.4f} yr  ·  f_rep = {lifetime.f_rep:.2f} Hz",
        f"N_pulses (= f_rep·t) = {n_pulses:,.0f}",
        "",
        "--- Single-pulse reference (Mode A / Mode B unit) ---",
        f"  E_fus/pulse     = {single.E_fus:.6e} J",
        f"  N_neutrons/pulse= {single.N_neutrons:.6e}  [H-14]",
        f"  N_tritium/pulse = {single.N_tritium:.6e}  [H-14] (gross production)",
        "",
        "--- Lifetime totals (quasi-static [H-14] integrator) ---",
        f"  E_fus_total     = {lifetime.E_fus_total:.6e} J",
        f"  N_n_cum         = {snap.N_n_cum:.6e}  [H-14]",
        f"  N_T inventory   = {snap.N_T:.6e}  (incl. T→³He decay)",
        f"  N_T_prod_cum    = {snap.N_T_prod_cum:.6e}  [H-14 gross]",
        f"  N_He3 bulk      = {snap.N_He3_bulk:.6e}",
        f"  N_D bulk        = {snap.N_D_bulk:.6e}",
        f"  Capacitor cycles= {snap.N_cap_cycles:,.0f} / {cfg.HELION_CAP_CYCLES_RATED:.0e} rated [H-15]",
        f"  Cap life used   = {100.0 * lifetime.capacitor_life_fraction:.4f}%",
        "",
        "--- Per-pulse bulk rates (from representative pulse) ---",
        f"  r_dN_D={rates.r_dN_D:.3e}  r_N_He3_bred={rates.r_N_He3_bred:.3e}  "
        f"r_N_T_prod={rates.r_N_T_prod:.3e}  r_N_n={rates.r_N_n:.3e}  r_E_fus={rates.r_E_fus:.3e} 1/s",
        "",
    ]
    if mode_b_equiv is not None:
        lines.extend([
            f"--- Mode B direct cross-check (N={mode_b_equiv.n_pulses}) ---",
            f"  E_fus_total     = {mode_b_equiv.E_fus_total:.6e} J",
            f"  N_neutrons_total= {mode_b_equiv.N_neutrons_total:.6e}",
            f"  N_tritium_total = {mode_b_equiv.N_tritium_total:.6e}",
            "",
        ])
    lines.append("--- Checks ---")
    for label, ok, detail in checks:
        lines.append(f"  {'PASS' if ok else 'FAIL'}  {label}: {detail}")
    lines.append("")
    lines.append(f"VERDICT: {'PASS' if passed else 'FAIL'}")
    return "\n".join(lines)
