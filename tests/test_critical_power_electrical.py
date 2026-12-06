"""Critical-power search for electrical / DNBR KPIs (ui/transient.py)."""

from __future__ import annotations

import pytest

from config import RHO_EXCESS_BOC_PCM
from ui import transient as tr
from ui.kpi_card import KPICard, StatusLevel, _build_card_html


@pytest.fixture
def rho_excess_dk_k() -> float:
    return RHO_EXCESS_BOC_PCM / 1e5


def test_net_rho_differs_above_rated_when_supercritical(rho_excess_dk_k: float) -> None:
    """Trial power > 1 must not be clamped to rated for the critical search."""
    kwargs = dict(
        rod_worth_pcm=0.0,
        boron_ppm=1050.0,
        flow_frac=1.0,
        rod_frac=0.0,
        rho_excess_dk_k=rho_excess_dk_k,
    )
    rho_rated = tr._net_rho_pcm_at_power(1.0, **kwargs)
    rho_above = tr._net_rho_pcm_at_power(1.25, **kwargs)
    assert rho_rated > 0.0
    assert rho_above < rho_rated


def test_critical_power_resolves_above_rated_not_pegged_at_125(rho_excess_dk_k: float) -> None:
    crit, capped = tr._find_critical_power_fraction(
        rod_worth_pcm=0.0,
        boron_ppm=1050.0,
        flow_frac=1.0,
        rod_frac=0.0,
        rho_excess_dk_k=rho_excess_dk_k,
    )
    assert 1.0 < crit < 1.25
    assert capped is False
    assert abs(tr._net_rho_pcm_at_power(crit, rod_worth_pcm=0.0, boron_ppm=1050.0,
                                       flow_frac=1.0, rod_frac=0.0,
                                       rho_excess_dk_k=rho_excess_dk_k)) < 5.0


def test_deeply_supercritical_boron_zero_flags_search_cap(rho_excess_dk_k: float) -> None:
    crit, capped = tr._find_critical_power_fraction(
        rod_worth_pcm=0.0,
        boron_ppm=0.0,
        flow_frac=1.0,
        rod_frac=0.0,
        rho_excess_dk_k=rho_excess_dk_k,
    )
    assert crit == tr._PWR_CRIT_SEARCH_MAX
    assert capped is True
    op, supercritical = tr._operating_power_fraction(1.0, crit)
    assert supercritical is True
    assert op == pytest.approx(1.0)


def test_electrical_meta_supercritical_at_zero_boron() -> None:
    desc, status = tr._electrical_snapshot_meta(
        power_frac=1.0,
        power_pct=100,
        operating_power_frac=1.0,
        crit_power_frac=3.0,
        crit_search_capped=True,
        rho_pcm=10332.0,
        eta_thermal=0.33,
        supercritical=True,
    )
    assert "Supercritical" in desc
    assert ">300%" in desc
    assert "+10332" in desc
    assert status == StatusLevel.TRIP


def test_kpi_criticality_aligned_at_operating_power(rho_excess_dk_k: float) -> None:
    """k, rho, and electrical status share the same operating-power snapshot."""
    boron = 1000.0
    crit, _ = tr._find_critical_power_fraction(
        rod_worth_pcm=0.0,
        boron_ppm=boron,
        flow_frac=1.0,
        rod_frac=0.0,
        rho_excess_dk_k=rho_excess_dk_k,
    )
    op, sup = tr._operating_power_fraction(1.0, crit)
    rho = tr._net_rho_pcm_at_power(
        op,
        rod_worth_pcm=0.0,
        boron_ppm=boron,
        flow_frac=1.0,
        rod_frac=0.0,
        rho_excess_dk_k=rho_excess_dk_k,
    )
    stat = tr._criticality_status_from_rho(rho)
    _, elec_stat = tr._electrical_snapshot_meta(
        power_frac=1.0,
        power_pct=100,
        operating_power_frac=op,
        crit_power_frac=crit,
        crit_search_capped=False,
        rho_pcm=rho,
        eta_thermal=0.33,
        supercritical=sup,
    )
    assert abs(rho) > 400.0
    assert stat == StatusLevel.TRIP
    assert elec_stat == StatusLevel.TRIP


def test_mwe_rises_with_boron_before_rated_cap(rho_excess_dk_k: float) -> None:
    """Lowering boron raises MWe until critical power hits rated."""
    from config import P_RATED_TH

    mwe_hi = tr._electric_mwe(
        tr._operating_power_fraction(1.0, tr._find_critical_power_fraction(
            rod_worth_pcm=0.0, boron_ppm=1200.0, flow_frac=1.0,
            rod_frac=0.0, rho_excess_dk_k=rho_excess_dk_k,
        )[0])[0],
        1.0,
        tr._outlet_temp_from_power(P_RATED_TH, 1.0),
        0.43,
    )
    mwe_mid = tr._electric_mwe(
        tr._operating_power_fraction(1.0, tr._find_critical_power_fraction(
            rod_worth_pcm=0.0, boron_ppm=1080.0, flow_frac=1.0,
            rod_frac=0.0, rho_excess_dk_k=rho_excess_dk_k,
        )[0])[0],
        1.0,
        tr._outlet_temp_from_power(P_RATED_TH, 1.0),
        0.43,
    )
    assert mwe_mid > mwe_hi + 100.0


def test_trip_electrical_card_shows_trip_label_and_red_bar() -> None:
    card = KPICard(
        "Electrical power",
        1695.0,
        "MWe",
        limit=847.0,
        warning_threshold=1440.0,
        direction="higher_is_safer",
        description="Supercritical trip",
        value_override="Trip",
        status_override=StatusLevel.TRIP,
    )
    html = _build_card_html(card)
    assert "Trip" in html
    assert "1695" not in html
    assert "MWe" not in html
    assert "kl-trip" in html
    assert "kl-number-trip" in html
    assert "width:100.0%" in html
    assert "#e74c3c" in html


def test_coastdown_kpis_reflect_commanded_subcriticality(rho_excess_dk_k: float) -> None:
    """High boron at 100 % command: ρ and k_eff show subcriticality at commanded power."""
    from config import K_XE, K_SM, P_RATED_TH
    from physics.reactivity import reactivity_components_pcm
    from physics.steady_state import run_pwr
    from ui.kpi_card import KPICard, StatusLevel, electric_power_display_max_mwe, make_keff_card, make_reactivity_card

    boron = 1080.0
    crit, _ = tr._find_critical_power_fraction(
        rod_worth_pcm=0.0, boron_ppm=boron, flow_frac=1.0,
        rod_frac=0.0, rho_excess_dk_k=rho_excess_dk_k,
    )
    op, sup = tr._operating_power_fraction(1.0, crit)
    assert not sup
    assert op < 0.98
    result = run_pwr({
        "power_fraction": 1.0,
        "control_rod_worth_pcm": 0.0,
        "boron_ppm": boron,
        "coolant_flow_fraction": 1.0,
        "burnup_MWd_tU": 0.0,
        "time_since_scram_s": None,
    })
    xe = -result["xenon_pcm"] / (K_XE * 1e5)
    sm = -result["samarium_pcm"] / (K_SM * 1e5)
    comps = reactivity_components_pcm(
        T_fuel_C=result["fuel_temp_C"],
        T_mod_C=result["core_outlet_temp_C"],
        void_fraction=0.0,
        B_ppm=boron,
        rod_fraction_inserted=0.0,
        Xe=xe,
        Sm=sm,
        burnup_MWdtU=0.0,
        rho_excess_dk_k=rho_excess_dk_k,
    )
    rho = float(comps["total"])
    assert rho < -50.0
    k = tr._k_eff_from_rho_pcm(rho)
    assert k < 1.0
    assert k == pytest.approx(1.0 / (1.0 - rho / 1e5), rel=1e-9)
    stat = tr._criticality_status_from_rho(rho)
    _, elec_stat = tr._electrical_snapshot_meta(
        power_frac=1.0, power_pct=100, operating_power_frac=op,
        crit_power_frac=crit, crit_search_capped=False,
        rho_pcm=rho, eta_thermal=0.33, supercritical=sup,
    )
    mwe = tr._electric_mwe(op, 1.0, tr._outlet_temp_from_power(op * P_RATED_TH, 1.0), 0.33)
    elec = KPICard(
        "Electrical power", mwe, "MWe",
        limit=mwe * 0.50, warning_threshold=mwe * 0.85,
        direction="higher_is_safer", description="coastdown",
        display_max=electric_power_display_max_mwe(P_RATED_TH),
        status_override=elec_stat,
    )
    assert make_keff_card(k, status_override=stat).status == StatusLevel.NORMAL
    assert make_reactivity_card(rho, status_override=stat).status == StatusLevel.NORMAL
    assert elec.status == StatusLevel.NORMAL


def test_operating_power_respects_command_not_rated_cap(rho_excess_dk_k: float) -> None:
    """Sustainable power must be min(command, critical), not min(critical, 1.0)."""
    crit, _ = tr._find_critical_power_fraction(
        rod_worth_pcm=0.0, boron_ppm=1200.0, flow_frac=1.0,
        rod_frac=0.0, rho_excess_dk_k=rho_excess_dk_k,
    )
    op, _ = tr._operating_power_fraction(0.70, crit)
    assert op == pytest.approx(min(0.70, crit), rel=1e-6)
    assert op <= 0.70


def test_dnbr_tracks_boron_in_coastdown_region(rho_excess_dk_k: float) -> None:
    """Lowering boron raises sustainable power and worsens DNBR until command is reached."""
    from config import P_RATED_TH, SAT_TEMP_PRIMARY_C, SAT_LIQUID_ENTHALPY_KJ_KG, CP_COOLANT, PRIMARY_PRESSURE_PSIA
    from physics.thermal_hydraulics import dnbr

    def _dnbr_at_boron(boron: float) -> float:
        crit, _ = tr._find_critical_power_fraction(
            rod_worth_pcm=0.0, boron_ppm=boron, flow_frac=1.0,
            rod_frac=0.0, rho_excess_dk_k=rho_excess_dk_k,
        )
        op, sup = tr._operating_power_fraction(1.0, crit)
        assert not sup
        q = op * tr._Q_LINEAR_RATED_KW_M
        t_out = tr._outlet_temp_from_power(op * P_RATED_TH, 1.0)
        h = SAT_LIQUID_ENTHALPY_KJ_KG - (CP_COOLANT / 1000.0) * (SAT_TEMP_PRIMARY_C - t_out)
        return dnbr(q, PRIMARY_PRESSURE_PSIA, tr._G_RATED_KG_M2S, h, flow_frac=1.0).value

    d_hi = _dnbr_at_boron(1200.0)
    d_mid = _dnbr_at_boron(1100.0)
    d_lo = _dnbr_at_boron(1080.0)
    assert d_hi > d_mid > d_lo


def test_dnbr_worsens_with_boron_in_supercritical_region(rho_excess_dk_k: float) -> None:
    """At 100 % command, lowering boron raises critical power and tightens DNBR."""
    from config import P_RATED_TH, SAT_TEMP_PRIMARY_C, SAT_LIQUID_ENTHALPY_KJ_KG, CP_COOLANT, PRIMARY_PRESSURE_PSIA
    from physics.thermal_hydraulics import dnbr

    def _dnbr_at_boron(boron: float) -> float:
        crit, _ = tr._find_critical_power_fraction(
            rod_worth_pcm=0.0, boron_ppm=boron, flow_frac=1.0,
            rod_frac=0.0, rho_excess_dk_k=rho_excess_dk_k,
        )
        _, sup = tr._operating_power_fraction(1.0, crit)
        assert sup
        assert crit > 1.0
        q = crit * tr._Q_LINEAR_RATED_KW_M
        t_out = tr._outlet_temp_from_power(crit * P_RATED_TH, 1.0)
        h = SAT_LIQUID_ENTHALPY_KJ_KG - (CP_COOLANT / 1000.0) * (SAT_TEMP_PRIMARY_C - t_out)
        return dnbr(q, PRIMARY_PRESSURE_PSIA, tr._G_RATED_KG_M2S, h, flow_frac=1.0).value

    d_1050 = _dnbr_at_boron(1050.0)
    d_900 = _dnbr_at_boron(900.0)
    d_150 = _dnbr_at_boron(150.0)
    assert d_1050 > d_900 > d_150
    assert d_1050 != d_150


def test_kpi_rho_matches_ledger_and_keff_formula(rho_excess_dk_k: float) -> None:
    """Net ρ KPI must equal ledger total; k_eff must follow k = 1/(1 − ρ)."""
    from config import K_XE, K_SM
    from physics.reactivity import reactivity_components_pcm
    from physics.steady_state import run_pwr

    for boron in (1200.0, 1000.0, 800.0):
        result = run_pwr({
            "power_fraction": 1.0,
            "control_rod_worth_pcm": 0.0,
            "boron_ppm": boron,
            "coolant_flow_fraction": 1.0,
            "burnup_MWd_tU": 0.0,
            "time_since_scram_s": None,
        })
        xe = -result["xenon_pcm"] / (K_XE * 1e5)
        sm = -result["samarium_pcm"] / (K_SM * 1e5)
        comps = reactivity_components_pcm(
            T_fuel_C=result["fuel_temp_C"],
            T_mod_C=result["core_outlet_temp_C"],
            void_fraction=0.0,
            B_ppm=boron,
            rod_fraction_inserted=0.0,
            Xe=xe,
            Sm=sm,
            burnup_MWdtU=0.0,
            rho_excess_dk_k=rho_excess_dk_k,
        )
        rho = float(comps["total"])
        rho_net = tr._net_rho_pcm_at_power(
            1.0,
            rod_worth_pcm=0.0,
            boron_ppm=boron,
            flow_frac=1.0,
            rod_frac=0.0,
            rho_excess_dk_k=rho_excess_dk_k,
        )
        assert rho == pytest.approx(rho_net, abs=0.5)
        k = tr._k_eff_from_rho_pcm(rho)
        assert k == pytest.approx(1.0 / (1.0 - rho / 1e5), rel=1e-9)
