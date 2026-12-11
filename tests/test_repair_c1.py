"""Phase C1 — failing tests first against current production (validity / DNBR / centerline).

These assert the *desired* Decision 1–2 contracts. They must fail on pre-C2 code.
Exact failure strings are recorded in docs/gates/repair-c.md.
"""

from __future__ import annotations

import math
import re

import numpy as np
import pytest

import config as cfg
from config import (
    CP_COOLANT,
    MDOT_RATED,
    P_RATED_TH,
    PRIMARY_PRESSURE_PSIA,
    SAT_LIQUID_ENTHALPY_KJ_KG,
    SAT_TEMP_PRIMARY_C,
)
from models.pwr.thermal import fuel_radial_profile
from physics.thermal_hydraulics import dnbr
from scenarios.library import LOFA, SBO, SCRAM
from solvers.short_scale import (
    build_steady_state,
    find_critical_power_fraction,
    ode_steady_snapshot,
    run_pwr_short,
)
from ui.kpi_card import StatusLevel, _build_card_html, make_dnbr_card
from ui.transient import _G_RATED_KG_M2S, _Q_LINEAR_RATED_KW_M, _outlet_temp_from_power


def _dnbr_at(power_frac: float, flow_frac: float) -> tuple[float, float]:
    """Algebraic DNBR + predicted outlet [°C] matching the Transient KPI path shape."""
    T_out = _outlet_temp_from_power(power_frac * float(P_RATED_TH), flow_frac)
    h = SAT_LIQUID_ENTHALPY_KJ_KG - (CP_COOLANT / 1000.0) * (
        SAT_TEMP_PRIMARY_C - T_out
    )
    val = dnbr(
        q_linear_kW_m=power_frac * _Q_LINEAR_RATED_KW_M,
        P_psia=PRIMARY_PRESSURE_PSIA,
        G_kg_m2s=_G_RATED_KG_M2S,
        h_local_kJ_kg=h,
        flow_frac=max(flow_frac, 1e-12),
    ).value
    return float(val), float(T_out)


def _call(builder):
    if builder is None:
        return None
    return builder() if callable(builder) else builder


def _run_scenario(sc):
    y0, bias = build_steady_state(1.0)
    t_end = float(sc.duration_s)
    t_eval = np.linspace(0.0, t_end, 61)
    sol = run_pwr_short(
        (0.0, t_end),
        y0,
        rho_bias=bias,
        t_eval=t_eval,
        rho_ext_func=_call(sc.build_rho_ext),
        flow_frac_func=_call(sc.build_flow_frac),
        decay_heat_func=_call(sc.build_decay_heat),
        heatsink_frac_func=_call(sc.build_heatsink_frac),
    )
    assert sol.success
    return sol


def test_c1_invalid_domain_api_exists_for_zero_flow_at_power() -> None:
    """Decision 2: 100% power / 0% flow must be an explicit invalid steady domain."""
    from ui import transient as tr

    assert hasattr(tr, "pwr_steady_domain_status"), (
        "missing pwr_steady_domain_status — 100%/0% flow still presents ordinary KPIs"
    )
    status = tr.pwr_steady_domain_status(power_frac=1.0, flow_frac=0.0)
    assert status.valid is False
    assert "flow" in status.reason.lower() or "steady" in status.reason.lower()


def test_c1_100pct_power_1pct_flow_not_ordinary_normal_snapshot() -> None:
    """100% power / 1% flow must not present absurd fuel/−ρ as calm NORMAL."""
    snap = ode_steady_snapshot(
        1.0,
        B_ppm=float(cfg.PWR_DEFAULT_BORON_PPM),
        mdot_kg_s=0.01 * float(MDOT_RATED),
        rod_fraction=0.0,
        force_critical=False,
    )
    assert snap.T_fuel_C > 3000.0  # reproduces the absurd thermal state
    assert snap.rho_net_pcm < -1.0e5

    from ui import transient as tr

    assert hasattr(tr, "pwr_steady_domain_status")
    status = tr.pwr_steady_domain_status(power_frac=1.0, flow_frac=0.01)
    assert status.valid is False
    # Deep negative ρ must not be Decision-3 NORMAL while domain is invalid.
    from ui.kpi_card import reactivity_status_from_rho_pcm

    # Even if reactivity_status is SHUTDOWN, domain banner is required.
    _ = reactivity_status_from_rho_pcm(snap.rho_net_pcm)
    assert "invalid" in status.reason.lower() or "domain" in status.reason.lower()


def test_c1_dnbr_does_not_rise_when_flow_drops_into_saturation() -> None:
    """Fixed 100% power: flow 100%→10% must not raise DNBR while outlet ≥ T_sat."""
    d100, t100 = _dnbr_at(1.0, 1.0)
    d10, t10 = _dnbr_at(1.0, 0.1)
    assert 1.60 < d100 < 1.75  # ~1.66 at rated (project baseline)
    assert t10 >= SAT_TEMP_PRIMARY_C - 0.5

    from physics.thermal_hydraulics import dnbr_validity

    v10 = dnbr_validity(power_frac=1.0, flow_frac=0.1, T_outlet_C=t10)
    assert v10.in_domain is False, (
        f"10% flow at saturation still in DNBR domain: DNBR {d100:.3f}→{d10:.3f}"
    )


def test_c1_lofa_end_dnbr_not_normal_above_saturation() -> None:
    """LOFA end state: coolant at/above saturation must not show DNBR 10 NORMAL."""
    sol = _run_scenario(LOFA)
    Tcool = float(sol.y[8, -1])
    n = max(float(sol.y[0, -1]), 0.0)
    flow_f = _call(LOFA.build_flow_frac)
    ff = float(flow_f(LOFA.duration_s))
    h = SAT_LIQUID_ENTHALPY_KJ_KG - (CP_COOLANT / 1000.0) * (
        SAT_TEMP_PRIMARY_C - Tcool
    )
    raw = dnbr(
        q_linear_kW_m=max(n, 1e-12) * _Q_LINEAR_RATED_KW_M,
        P_psia=PRIMARY_PRESSURE_PSIA,
        G_kg_m2s=_G_RATED_KG_M2S,
        h_local_kJ_kg=h,
        flow_frac=max(ff, 1e-9),
    ).value
    assert Tcool >= SAT_TEMP_PRIMARY_C - 1.0

    from physics.thermal_hydraulics import dnbr_validity

    v = dnbr_validity(
        power_frac=n, flow_frac=ff, T_outlet_C=Tcool, total_heat_W=n * float(P_RATED_TH)
    )
    assert v.in_domain is False
    # Display path must not present clamped 10.00 as NORMAL.
    card = make_dnbr_card(raw if math.isfinite(raw) else 0.0)
    html = _build_card_html(card)
    assert "NORMAL" not in html or card.kind.name != "SAFETY"


def test_c1_zero_power_dnbr_not_default_hfp_normal() -> None:
    """Zero commanded power must not reuse critical-power DNBR ≈1.67 as NORMAL."""
    crit, _ = find_critical_power_fraction(
        B_ppm=float(cfg.PWR_DEFAULT_BORON_PPM),
        flow_frac=1.0,
        rod_fraction=0.0,
    )
    # Reproduce the buggy UI path: q from crit while commanded power is 0.
    d_bug, _ = _dnbr_at(crit, 1.0)
    assert abs(d_bug - 1.670) < 0.05

    from physics.thermal_hydraulics import dnbr_validity

    v = dnbr_validity(power_frac=0.0, flow_frac=1.0, T_outlet_C=293.0, total_heat_W=0.0)
    assert v.in_domain is False
    assert "heat" in v.reason.lower() or "zero" in v.reason.lower()


@pytest.mark.parametrize("sc", [SCRAM, SBO], ids=["scram", "sbo"])
def test_c1_scram_sbo_centerline_not_below_fuel_average(sc) -> None:
    """Valid centerline must never sit below the corresponding fuel average."""
    sol = _run_scenario(sc)
    Tfuel = float(sol.y[7, -1])
    Tcool = float(sol.y[8, -1])
    n = max(float(sol.y[0, -1]), 0.0)
    Tcl, _, _ = fuel_radial_profile(n * float(P_RATED_TH), Tcool)
    assert Tcl + 1e-6 >= Tfuel, (
        f"{sc.name}: centerline {Tcl:.2f} °C < fuel average {Tfuel:.2f} °C"
    )


def test_c1_zero_power_explainer_not_large_positive_when_rho_negative() -> None:
    """Explainer must follow actual ρ sign / boron / rods — not always 'large positive'."""
    from ui import transient as tr

    assert hasattr(tr, "zero_power_explainer_text")
    text = tr.zero_power_explainer_text(
        rho_pcm=-9493.0,
        k_eff=0.913,
        boron_ppm=2000.0,
        rod_frac=0.5,
        T_fuel_C=293.0,
    )
    assert "large positive" not in text.lower()
    assert "negative" in text.lower() or "subcritical" in text.lower() or "shutdown" in text.lower()


def test_c1_boron_zero_and_eta_above_carnot_get_validity_treatment() -> None:
    """Boron=0 and η>Carnot must not present as ordinary calm snapshots."""
    from ui import transient as tr
    from models.pwr import efficiency as em

    assert hasattr(tr, "pwr_snapshot_validity")
    carnot = float(em.carnot_efficiency())
    v_b = tr.pwr_snapshot_validity(boron_ppm=0.0, eta_thermal=0.33, power_frac=1.0)
    v_e = tr.pwr_snapshot_validity(
        boron_ppm=float(cfg.PWR_DEFAULT_BORON_PPM),
        eta_thermal=min(0.99, carnot + 0.10),
        power_frac=1.0,
    )
    assert v_b.valid is False
    assert v_e.valid is False
    assert "boron" in v_b.reason.lower()
    assert "carnot" in v_e.reason.lower() or "efficiency" in v_e.reason.lower()


def test_c1_msr_zero_flow_heat_rise_not_unchanged_without_banner() -> None:
    """MSR heat rise must use actual flow; zero/no-flow is N/A or bannered."""
    from ui import msr_dashboard as md

    assert hasattr(md, "msr_core_heat_rise_C")
    d_rated = md.msr_core_heat_rise_C(power_frac=1.0, flow_frac=1.0)
    d_zero = md.msr_core_heat_rise_C(power_frac=1.0, flow_frac=0.0)
    # Must not silently return the same °C as rated flow.
    assert d_zero != d_rated or d_zero is None
    assert d_zero is None or (isinstance(d_zero, float) and math.isnan(d_zero))
