"""Phase C1 — production-path failing tests (rewritten for C2–C5 gate).

Exercises helpers that ``ui.transient`` / MSR / efficiency / KPI factories must
call. Helper-only stubs that are never imported by production UI do not count.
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
from models.pwr.efficiency import carnot_efficiency, plant_electrical_mwe
from physics.pwr_domain import (
    K_EFF_WARN_EXACT,
    dnbr_project_validity,
    predicted_bulk_outlet_C,
    pwr_steady_domain_status,
)
from scenarios.library import LOFA, SBO, SCRAM
from solvers.short_scale import build_steady_state, run_pwr_short
from ui.kpi_card import _build_card_html, make_dnbr_card, make_dnbr_na_card, make_keff_card
from ui.transient import (
    _G_RATED_KG_M2S,
    _Q_LINEAR_RATED_KW_M,
    centerline_card_for_state,
    dnbr_card_for_state,
    invalid_domain_banner_markdown,
    should_suppress_slider_ode,
    zero_power_explainer_text,
)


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


def test_c1_production_imports_domain_helpers() -> None:
    """ui.transient must import/use the domain helpers (not dead code)."""
    import ui.transient as tr

    src = open(tr.__file__, encoding="utf-8").read()
    assert "pwr_steady_domain_status" in src
    assert "dnbr_card_for_state" in src
    assert "invalid_domain_banner_markdown" in src
    assert "should_suppress_slider_ode" in src


def test_c1_100pct_zero_flow_invalid_hides_kpis_and_ode() -> None:
    dom = pwr_steady_domain_status(1.0, 0.0)
    assert dom.valid is False
    assert dom.predicted_outlet_C == pytest.approx(float(cfg.T_INLET), abs=0.1)
    banner = invalid_domain_banner_markdown(dom)
    assert "flow" in banner.lower() or "forced" in banner.lower()
    assert f"{dom.predicted_outlet_C:.1f}" in banner or "outlet" in banner.lower()
    assert should_suppress_slider_ode(dom, boron_validity=False) is True


def test_c1_100pct_1pct_flow_invalid_by_saturation() -> None:
    tout = predicted_bulk_outlet_C(1.0, 0.01)
    assert tout > 3000.0
    dom = pwr_steady_domain_status(1.0, 0.01)
    assert dom.valid is False
    assert dom.predicted_outlet_C >= SAT_TEMP_PRIMARY_C
    assert should_suppress_slider_ode(dom, boron_validity=False) is True


def test_c1_valid_reduced_power_flow_remains_valid() -> None:
    """50%/50% stays inside domain (Decision 2 reduced valid case)."""
    dom = pwr_steady_domain_status(0.5, 0.5)
    assert dom.valid is True
    assert dom.predicted_outlet_C < SAT_TEMP_PRIMARY_C
    assert should_suppress_slider_ode(dom, boron_validity=False) is False


def test_c1_dnbr_n_a_when_flow_drops_below_envelope_or_saturated() -> None:
    """P100 F100→10%: outlet sat + flow outside 50–100% → N/A, not rising NORMAL."""
    v100 = dnbr_project_validity(
        flow_frac=1.0, T_outlet_C=328.5, total_heat_W=float(P_RATED_TH)
    )
    assert v100.in_domain is True

    tout10 = predicted_bulk_outlet_C(1.0, 0.1)
    v10 = dnbr_project_validity(
        flow_frac=0.1, T_outlet_C=tout10, total_heat_W=float(P_RATED_TH)
    )
    assert v10.in_domain is False

    card = dnbr_card_for_state(
        flow_frac=0.1,
        T_outlet_C=tout10,
        total_heat_W=float(P_RATED_TH),
        q_linear_kW_m=1.0 * _Q_LINEAR_RATED_KW_M,
        G_rated=_G_RATED_KG_M2S,
    )
    html = _build_card_html(card)
    assert "N/A" in html
    assert "NORMAL" not in html


def test_c1_lofa_dnbr_n_a_not_capped_normal() -> None:
    sol = _run_scenario(LOFA)
    Tcool = float(sol.y[8, -1])
    n = max(float(sol.y[0, -1]), 0.0)
    flow_f = _call(LOFA.build_flow_frac)
    ff = float(flow_f(LOFA.duration_s))
    decay_f = _call(LOFA.build_decay_heat)
    decay_W = float(decay_f(LOFA.duration_s)) if decay_f else 0.0
    total_heat = n * float(P_RATED_TH) + decay_W
    assert Tcool >= SAT_TEMP_PRIMARY_C - 1.0

    card = dnbr_card_for_state(
        flow_frac=ff,
        T_outlet_C=Tcool,
        total_heat_W=total_heat,
        q_linear_kW_m=(total_heat / float(P_RATED_TH)) * _Q_LINEAR_RATED_KW_M,
        G_rated=_G_RATED_KG_M2S,
        description="LOFA end-state",
    )
    html = _build_card_html(card)
    assert "N/A" in html
    assert "NORMAL" not in html
    assert "10.00" not in html and ">10<" not in html


def test_c1_zero_power_dnbr_n_a() -> None:
    card = dnbr_card_for_state(
        flow_frac=1.0,
        T_outlet_C=293.0,
        total_heat_W=0.0,
        q_linear_kW_m=0.0,
        G_rated=_G_RATED_KG_M2S,
    )
    html = _build_card_html(card)
    assert "N/A" in html
    assert "NORMAL" not in html


@pytest.mark.parametrize("sc", [SCRAM, SBO, LOFA], ids=["scram", "sbo", "lofa"])
def test_c1_scenario_centerline_is_n_a(sc) -> None:
    card = centerline_card_for_state(
        is_scenario_end_state=True,
        scenario_key=sc.name,
        power_frac=0.0,
        T_cool_C=300.0,
        domain_valid=True,
    )
    html = _build_card_html(card)
    assert "N/A" in html
    assert "NORMAL" not in html
    assert "scenario" in html.lower() or sc.name in html.lower() or "transient" in html.lower()


def test_c1_steady_centerline_average_rod_label() -> None:
    card = centerline_card_for_state(
        is_scenario_end_state=False,
        scenario_key=None,
        power_frac=1.0,
        T_cool_C=328.5,
        domain_valid=True,
    )
    html = _build_card_html(card)
    assert "N/A" not in html or "approx" in html.lower()
    assert "average-rod" in html.lower() or "average rod" in html.lower() or "approx" in html.lower()


def test_c1_zero_power_explainer_conditioned_on_sign() -> None:
    pos = zero_power_explainer_text(
        rho_pcm=4901.9, k_eff=1.05155, boron_ppm=1067.0, rod_frac=0.0, T_fuel_C=293.0
    )
    assert "positive" in pos.lower()
    neg = zero_power_explainer_text(
        rho_pcm=-9493.0, k_eff=0.913, boron_ppm=2000.0, rod_frac=0.5, T_fuel_C=293.0
    )
    assert "large positive" not in neg.lower()
    assert "negative" in neg.lower() or "subcritical" in neg.lower() or "shutdown" in neg.lower()


def test_c1_eta_outlet_correction_deleted_dialed_is_eta() -> None:
    """Dialed η is η — no unsourced outlet-temperature correction."""
    cold = plant_electrical_mwe(1.0, 1.0, 293.0, 0.33)
    design = plant_electrical_mwe(1.0, 1.0, 325.5, 0.33)
    assert cold == pytest.approx(design, rel=1e-12)
    assert cold == pytest.approx(0.33 * (P_RATED_TH / 1e6), rel=1e-9)

    carnot = carnot_efficiency()
    over = plant_electrical_mwe(1.0, 1.0, 325.5, 0.50)
    assert over / (P_RATED_TH / 1e6) > carnot


def test_c1_msr_low_flow_heat_rise_n_a_not_2803C() -> None:
    from ui.msr_dashboard import msr_core_heat_rise_C, msr_heat_rise_banner

    d_rated = msr_core_heat_rise_C(power_frac=1.0, flow_frac=1.0)
    assert d_rated is not None and 20.0 < d_rated < 40.0

    d_low = msr_core_heat_rise_C(power_frac=1.0, flow_frac=0.01)
    assert d_low is None
    banner = msr_heat_rise_banner(power_frac=1.0, flow_frac=0.01)
    assert banner
    assert "2803" not in (banner or "")


def test_c1_keff_warn_prints_exact_not_1_002() -> None:
    html = _build_card_html(make_keff_card(1.0))
    text = re.sub(r"<[^>]+>", " ", html)
    assert "1.002004" in text or "+200 pcm" in text
    # Must not print the rounded-only face without the exact form.
    assert not re.search(r"warn\s+1\.002(?!\d)", text)


def test_c1_mixed_state_banner_still_gated() -> None:
    from ui.transient import mixed_state_banner_text

    kwargs = dict(
        commanded_power_frac=0.5,
        operating_power_frac=0.5,
        rho_pcm_at_command=1224.0,
        rod_frac=0.0,
        boron_ppm=1067.0,
        crit_search_capped=False,
        fuel_temp_implies_full_power=False,
    )
    assert mixed_state_banner_text(**kwargs, is_scenario_end_state=False)
    assert mixed_state_banner_text(**kwargs, is_scenario_end_state=True) is None
