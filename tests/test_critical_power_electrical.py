"""Critical-power search for electrical / DNBR KPIs (ui/transient.py) — ODE path."""

from __future__ import annotations

import pytest

from solvers.short_scale import find_critical_power_fraction as _solver_crit
from ui import transient as tr
from ui.kpi_card import KPICard, StatusLevel, _build_card_html


def _find_critical_power_fraction(*, boron_ppm, flow_frac, rod_frac):
    """Production solver (the UI wrapper was deleted in Phase F)."""
    return _solver_crit(B_ppm=float(boron_ppm), flow_frac=float(flow_frac), rod_fraction=float(rod_frac), p_max=3.0)


def test_net_rho_differs_above_rated_when_supercritical() -> None:
    """Trial power > 1 must not be clamped to rated for the critical search."""
    kwargs = dict(boron_ppm=1050.0, flow_frac=1.0, rod_frac=0.0)
    rho_rated = tr._net_rho_pcm_at_power(1.0, **kwargs)
    rho_above = tr._net_rho_pcm_at_power(1.25, **kwargs)
    assert rho_rated > 0.0
    assert rho_above < rho_rated


def test_critical_power_resolves_above_rated_not_pegged_at_125() -> None:
    crit, capped = _find_critical_power_fraction(
        boron_ppm=1180.0, flow_frac=1.0, rod_frac=0.0,
    )
    assert 1.0 < crit < 1.25
    assert capped is False
    assert abs(tr._net_rho_pcm_at_power(
        crit, boron_ppm=1180.0, flow_frac=1.0, rod_frac=0.0,
    )) < 5.0


def test_deeply_supercritical_boron_zero_flags_search_cap() -> None:
    crit, capped = _find_critical_power_fraction(
        boron_ppm=0.0, flow_frac=1.0, rod_frac=0.0,
    )
    assert crit == 3.0
    assert capped is True
    op, supercritical = tr._operating_power_fraction(1.0, crit)
    assert supercritical is True
    assert op == pytest.approx(1.0)


def test_electrical_meta_supercritical_at_zero_boron() -> None:
    """Decision 4 — electrical footer carries context; no safety badge/status."""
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
    assert "300%" in desc
    assert "+10332" in desc
    assert "informational" in desc.lower()
    assert status is None


def test_kpi_criticality_aligned_at_operating_power() -> None:
    """k, rho, and electrical status share the same operating-power snapshot."""
    # Coastdown region: critical power < commanded → op = p_crit, ρ ≈ 0.
    boron = 1240.0
    crit, _ = _find_critical_power_fraction(
        boron_ppm=boron, flow_frac=1.0, rod_frac=0.0,
    )
    op, sup = tr._operating_power_fraction(1.0, crit)
    assert not sup
    assert op < 1.0
    rho = tr._net_rho_pcm_at_power(
        op, boron_ppm=boron, flow_frac=1.0, rod_frac=0.0,
    )
    stat = tr._criticality_status_from_rho(rho)
    _, elec_stat = tr._electrical_snapshot_meta(
        power_frac=1.0, power_pct=100, operating_power_frac=op,
        crit_power_frac=crit, crit_search_capped=False,
        rho_pcm=rho, eta_thermal=0.33, supercritical=sup,
    )
    assert abs(rho) < 50.0
    assert stat in (None, StatusLevel.NORMAL)
    assert elec_stat in (None, StatusLevel.NORMAL)


def test_mwe_rises_with_boron_before_rated_cap() -> None:
    """Lowering boron raises MWe until critical power hits rated."""
    from config import P_RATED_TH

    def _mwe_at(boron: float) -> float:
        crit, _ = _find_critical_power_fraction(
            boron_ppm=boron, flow_frac=1.0, rod_frac=0.0,
        )
        op, _ = tr._operating_power_fraction(1.0, crit)
        return tr._electric_mwe(
            op, 1.0, tr._outlet_temp_from_power(op * P_RATED_TH, 1.0), 0.43,
        )

    assert _mwe_at(1240.0) > _mwe_at(1340.0) + 100.0


def test_informational_electrical_card_keeps_numeric_mwe_without_safety_badge() -> None:
    """Decision 4: electrical value stays numeric; no TRIP/NORMAL safety badge."""
    from ui.kpi_card import make_electrical_power_card

    card = make_electrical_power_card(0.0, nameplate_mwe=1060.0, eta_thermal=0.33)
    html = _build_card_html(card)
    assert "MWe" in html
    assert "nameplate" in html.lower() or "ref" in html.lower()
    assert "TRIP" not in html
    assert "NORMAL" not in html
    assert ">0<" in html or "0%" in html or ">0.<" in html or ">0</" in html


def test_coastdown_kpis_reflect_commanded_subcriticality() -> None:
    """High boron at 100 % command: ρ/k show Decision 3 subcritical/shutdown; elec informational."""
    from config import P_RATED_ELEC, P_RATED_TH
    from ui.kpi_card import make_electrical_power_card, make_keff_card, make_reactivity_card

    boron = 1350.0
    crit, _ = _find_critical_power_fraction(
        boron_ppm=boron, flow_frac=1.0, rod_frac=0.0,
    )
    op, sup = tr._operating_power_fraction(1.0, crit)
    assert not sup
    assert op < 0.98
    rho = tr._net_rho_pcm_at_power(
        1.0, boron_ppm=boron, flow_frac=1.0, rod_frac=0.0,
    )
    assert rho < -50.0
    k = tr._k_eff_from_rho_pcm(rho)
    assert k < 1.0
    assert k == pytest.approx(1.0 / (1.0 - rho / 1e5), rel=1e-9)
    stat = tr._criticality_status_from_rho(rho)
    assert stat in (StatusLevel.SUBCRITICAL, StatusLevel.SHUTDOWN)
    _, elec_stat = tr._electrical_snapshot_meta(
        power_frac=1.0, power_pct=100, operating_power_frac=op,
        crit_power_frac=crit, crit_search_capped=False,
        rho_pcm=rho, eta_thermal=0.33, supercritical=sup,
    )
    assert elec_stat is None
    mwe = tr._electric_mwe(op, 1.0, tr._outlet_temp_from_power(op * P_RATED_TH, 1.0), 0.33)
    nameplate = float(P_RATED_ELEC) / 1e6
    elec = make_electrical_power_card(mwe, nameplate_mwe=nameplate, eta_thermal=0.33)
    assert make_keff_card(k).status == stat
    assert make_reactivity_card(rho).status == stat
    from ui.kpi_card import CardKind
    assert elec.kind is CardKind.INFORMATIONAL
    html = _build_card_html(elec)
    assert "TRIP" not in html and "NORMAL" not in html


def test_operating_power_respects_command_not_rated_cap() -> None:
    """Sustainable power must be min(command, critical), not min(critical, 1.0)."""
    crit, _ = _find_critical_power_fraction(
        boron_ppm=1350.0, flow_frac=1.0, rod_frac=0.0,
    )
    op, _ = tr._operating_power_fraction(0.70, crit)
    assert op == pytest.approx(min(0.70, crit), rel=1e-6)
    assert op <= 0.70


def test_dnbr_tracks_boron_in_coastdown_region() -> None:
    """Lowering boron raises sustainable power and worsens DNBR until command is reached."""
    from config import (
        CP_COOLANT, P_RATED_TH, PRIMARY_PRESSURE_PSIA,
        SAT_LIQUID_ENTHALPY_KJ_KG, SAT_TEMP_PRIMARY_C,
    )
    from physics.thermal_hydraulics import dnbr

    def _dnbr_at_boron(boron: float) -> float:
        crit, _ = _find_critical_power_fraction(
            boron_ppm=boron, flow_frac=1.0, rod_frac=0.0,
        )
        op, sup = tr._operating_power_fraction(1.0, crit)
        assert not sup
        q = op * tr._Q_LINEAR_RATED_KW_M
        t_out = tr._outlet_temp_from_power(op * P_RATED_TH, 1.0)
        h = SAT_LIQUID_ENTHALPY_KJ_KG - (CP_COOLANT / 1000.0) * (SAT_TEMP_PRIMARY_C - t_out)
        return dnbr(q, PRIMARY_PRESSURE_PSIA, tr._G_RATED_KG_M2S, h, flow_frac=1.0).value

    d_hi = _dnbr_at_boron(1350.0)
    d_mid = _dnbr_at_boron(1260.0)
    d_lo = _dnbr_at_boron(1220.0)
    assert d_hi > d_mid > d_lo


def test_dnbr_worsens_with_boron_in_supercritical_region() -> None:
    """At 100 % command, lowering boron raises critical power and tightens DNBR."""
    from config import (
        CP_COOLANT, P_RATED_TH, PRIMARY_PRESSURE_PSIA,
        SAT_LIQUID_ENTHALPY_KJ_KG, SAT_TEMP_PRIMARY_C,
    )
    from physics.thermal_hydraulics import dnbr

    def _dnbr_at_boron(boron: float) -> float:
        crit, _ = _find_critical_power_fraction(
            boron_ppm=boron, flow_frac=1.0, rod_frac=0.0,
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


def test_kpi_rho_matches_ledger_and_keff_formula() -> None:
    """Net ρ KPI must equal ODE ledger total; k_eff must follow k = 1/(1 − ρ)."""
    from solvers.short_scale import ode_steady_snapshot

    for boron in (1200.0, 1067.0, 1000.0):
        snap = ode_steady_snapshot(
            1.0, B_ppm=boron, rod_fraction=0.0, force_critical=False,
        )
        rho = float(snap.comps_pcm()["total"])
        rho_net = tr._net_rho_pcm_at_power(
            1.0, boron_ppm=boron, flow_frac=1.0, rod_frac=0.0,
        )
        assert rho_net == pytest.approx(rho, abs=0.5)
        k = tr._k_eff_from_rho_pcm(rho_net)
        assert k == pytest.approx(1.0 / (1.0 - rho_net / 1e5), rel=1e-9)
