"""
PWR steady-state / DNBR / snapshot validity domains (Phase C — Decisions 1–2).

Pure helpers consumed by ``ui.transient`` — no Streamlit. Bounds are **project
envelopes** unless cited otherwise; see ``docs/gates/repair-c.md``.
"""

from __future__ import annotations

from dataclasses import dataclass

from config import (
    BETA_TOTAL,
    CP_COOLANT,
    MDOT_RATED,
    P_RATED_TH,
    SAT_TEMP_PRIMARY_C,
    T_INLET,
)

# Decision 3 warn → exact k for face print (not rounded 1.002).
REACTIVITY_WARN_PCM = 200.0
K_EFF_WARN_EXACT = 1.0 / (1.0 - REACTIVITY_WARN_PCM / 1e5)  # ≈ 1.002004008…
# Prompt-supercritical boundary: ρ ≥ β_eff (Eq I.1.1a, 6-group Keepin β_total = 0.006502).
BETA_EFF_PCM = float(BETA_TOTAL) * 1e5  # 650.2 pcm

# DNBR project envelope (Tyler Phase C ruling) — not a Tong validation certificate.
DNBR_FLOW_MIN = 0.50
DNBR_FLOW_MAX = 1.00

# MSR core heat-rise project envelope (Phase C) — below this, ΔT is not an ordinary KPI.
MSR_HEAT_RISE_FLOW_MIN = 0.20


@dataclass(frozen=True)
class DomainStatus:
    """Steady-operating-point validity for algebraic KPIs / slider ODE."""

    valid: bool
    reason: str
    recovery: str
    predicted_outlet_C: float
    power_basis: str


@dataclass(frozen=True)
class DnbrValidity:
    in_domain: bool
    reason: str


def predicted_bulk_outlet_C(
    commanded_power_frac: float,
    flow_frac: float,
    *,
    p_rated_th_W: float = P_RATED_TH,
    t_inlet_C: float = T_INLET,
    mdot_rated_kg_s: float = MDOT_RATED,
    cp_J_kgK: float = CP_COOLANT,
) -> float:
    """
    Predicted bulk core outlet [°C] from commanded thermal power and flow.

    Power basis: ``commanded_power_frac × P_rated`` (sidebar Power %, not
    criticality-limited operating power). Eq I.1.4b energy balance.
    """
    if float(commanded_power_frac) <= 0.0:
        return float(t_inlet_C)
    if float(flow_frac) <= 0.0:
        return float("inf")
    mdot = float(flow_frac) * float(mdot_rated_kg_s)
    return float(t_inlet_C) + (
        float(commanded_power_frac) * float(p_rated_th_W) / (mdot * float(cp_J_kgK))
    )


def pwr_steady_domain_status(
    commanded_power_frac: float,
    flow_frac: float,
    *,
    t_sat_C: float = SAT_TEMP_PRIMARY_C,
) -> DomainStatus:
    """
    Decision 2 — valid single-phase steady operating point?

    Invalid when commanded power > 0 and (flow ≤ 0 or predicted bulk outlet ≥ T_sat).
    Zero commanded power remains the zero-power snapshot path (still "valid" here).
    """
    basis = (
        "commanded thermal power (sidebar Power % × rated MWth), "
        "not criticality-limited operating power"
    )
    pf = float(commanded_power_frac)
    ff = float(flow_frac)
    tout = predicted_bulk_outlet_C(pf, ff)

    if pf <= 0.0:
        return DomainStatus(
            valid=True,
            reason="Zero commanded power — zero-power snapshot path.",
            recovery="",
            predicted_outlet_C=tout,
            power_basis=basis,
        )

    if ff <= 0.0:
        return DomainStatus(
            valid=False,
            reason=(
                f"No forced flow at positive commanded power "
                f"({pf * 100:.0f}% rated). Heat-up is a transient problem, "
                f"not a single-phase steady operating point."
            ),
            recovery=(
                "Raise Coolant flow above 0%, or set Power to 0% for the "
                "zero-power snapshot."
            ),
            predicted_outlet_C=tout,
            power_basis=basis,
        )

    if tout >= float(t_sat_C):
        return DomainStatus(
            valid=False,
            reason=(
                f"Predicted bulk outlet {tout:.1f} °C ≥ T_sat {float(t_sat_C):.0f} °C "
                f"at commanded {pf * 100:.0f}% power / {ff * 100:.0f}% flow. "
                f"Outside the single-phase steady domain for this twin."
            ),
            recovery=(
                "Increase flow and/or reduce commanded power until predicted "
                f"outlet is below {float(t_sat_C):.0f} °C (e.g. 50%/50% remains valid)."
            ),
            predicted_outlet_C=tout,
            power_basis=basis,
        )

    return DomainStatus(
        valid=True,
        reason="Inside single-phase steady domain.",
        recovery="",
        predicted_outlet_C=tout,
        power_basis=basis,
    )


def dnbr_project_validity(
    *,
    flow_frac: float,
    T_outlet_C: float,
    total_heat_W: float,
    t_sat_C: float = SAT_TEMP_PRIMARY_C,
    is_scenario_end_state: bool = False,
    scenario_key: str | None = None,
) -> DnbrValidity:
    """
    DNBR project envelope (Phase C ruling + C.6.3 steady-state-only gate).

    In-domain only for valid steady-state snapshots when:
      • not a transient/scenario end-state (SCRAM, REA, LOFA, Boron Dilution, SBO → N/A)
      • flow_frac ∈ [0.50, 1.00]
      • bulk outlet < T_sat
      • total_heat_W finite and > 0
    Labelled project envelope — not a CHF correlation validation range.
    """
    if is_scenario_end_state:
        label = scenario_key or "transient scenario"
        return DnbrValidity(
            False,
            f"transient/scenario end-state ({label}) — DNBR is steady-state only",
        )
    ff = float(flow_frac)
    if not (DNBR_FLOW_MIN <= ff <= DNBR_FLOW_MAX):
        return DnbrValidity(
            False,
            f"flow {ff * 100:.0f}% outside DNBR project envelope "
            f"[{DNBR_FLOW_MIN * 100:.0f}–{DNBR_FLOW_MAX * 100:.0f}%]",
        )
    if not (float(T_outlet_C) < float(t_sat_C)):
        return DnbrValidity(
            False,
            f"bulk outlet {float(T_outlet_C):.1f} °C ≥ T_sat {float(t_sat_C):.0f} °C",
        )
    q = float(total_heat_W)
    if not (q == q) or q == float("inf") or q == float("-inf"):  # NaN/inf
        return DnbrValidity(False, "total heat is non-finite")
    if q <= 0.0:
        return DnbrValidity(False, "total heat ≤ 0 (need positive fission + decay heat)")
    return DnbrValidity(True, "inside DNBR project envelope")


def boron_prompt_excursion(
    *,
    rho_pcm: float,
    crit_search_capped: bool,
    supercritical: bool,
) -> tuple[bool, str]:
    """
    Prompt-supercritical / capped-search excursion validity (C.6.2).

    Prompt-supercritical holds ONLY when ρ ≥ β_eff (= BETA_TOTAL × 1e5 = 650.2 pcm).
    Between +200 pcm and β_eff the core is delayed-supercritical: WARNING/TRIP badges
    reflect the excess, and the 300 s slider ODE is allowed to run rather than being
    mislabelled prompt-supercritical or suppressed.

    Returns (needs_validity_treatment, reason).
    """
    _ = supercritical  # delayed-supercritical (< beta_eff) does not trigger prompt suppression
    rho = float(rho_pcm)
    if rho >= BETA_EFF_PCM:
        return (
            True,
            f"Prompt-supercritical (ρ = {rho:+.0f} pcm ≥ β_eff = {BETA_EFF_PCM:.1f} pcm) — "
            "beyond delayed-neutron control; slider ODE suppressed. Increase boron or insert rods.",
        )
    if crit_search_capped:
        return (
            True,
            "Critical-power search capped — boron/rods cannot find a critical "
            "point inside the search window; slider ODE is not an ordinary HFP twin.",
        )
    return False, ""
