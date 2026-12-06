# tests/test_kpi_card_thresholds.py — KPI status bands: green at nominal, red/orange when unsafe.

from __future__ import annotations

import config as cfg
from physics.msr import efficiency as msr_eff
from physics.msr import kinetics as msr_kin
from physics.steady_state import run_pwr
from physics.thermal_hydraulics import clad_outer_surface_temp
from ui.kpi_card import (
    KPICard,
    StatusLevel,
    electric_power_display_max_mwe,
    make_boron_card,
    make_dnbr_card,
    make_informational_card,
    make_keff_card,
    make_reactivity_card,
    make_transient_reactivity_card,
)


def _msr_transient_cards(power_frac: float = 1.0, flow_frac: float = 1.0, eta: float = 0.44):
    fuel_cycle = cfg.MSR_FUEL_CYCLE_ENRICHED_U
    beta_eff = msr_kin.beta_effective(flow_frac, fuel_cycle)
    _, _, beta_tot = msr_kin.delayed_neutron_set(fuel_cycle)
    p_th = cfg.P_RATED_MSR_TH * power_frac
    p_e_mwe = msr_eff.net_electric_power(p_th, eta) / 1e6
    p_e_rated = (cfg.P_RATED_MSR_TH / 1e6) * eta * max(power_frac, 1e-6)
    beta_pcm = beta_eff * 1e5
    beta_tot_pcm = beta_tot * 1e5
    dT = power_frac * cfg.P_RATED_MSR_TH / (cfg.MDOT_SALT_MSR * cfg.CP_SALT_MSR)
    circ = msr_kin.circulation_loss_pcm(flow_frac, fuel_cycle)
    return [
        KPICard(
            "Thermal power", p_th / 1e6, "MW",
            limit=cfg.P_RATED_MSR_TH / 1e6 * 1.2,
            warning_threshold=cfg.P_RATED_MSR_TH / 1e6 * 1.1,
            direction="lower_is_safer",
            description="test",
            display_max=cfg.P_RATED_MSR_TH / 1e6 * 1.3,
        ),
        KPICard(
            "Net electric", p_e_mwe, "MWe",
            limit=p_e_rated * 0.50,
            warning_threshold=p_e_rated * 0.85,
            direction="higher_is_safer",
            description="test",
            display_max=electric_power_display_max_mwe(cfg.P_RATED_MSR_TH),
        ),
        KPICard(
            "Delayed neutrons in core", beta_pcm, "pcm",
            limit=0.20 * beta_tot_pcm,
            warning_threshold=0.35 * beta_tot_pcm,
            direction="higher_is_safer",
            description="test",
            display_max=beta_tot_pcm,
        ),
        KPICard(
            "Core heat rise", dT, "°C", limit=60.0, warning_threshold=45.0,
            direction="lower_is_safer", description="test", display_max=70.0,
        ),
        KPICard(
            "Lost outside the core", circ, "pcm", limit=400.0, warning_threshold=300.0,
            direction="lower_is_safer", description="test", display_max=450.0,
        ),
    ]


def test_msr_nominal_transient_kpis_are_normal():
    """All MSR transient KPI cards stay green at 100 % power / nominal flow."""
    for card in _msr_transient_cards():
        assert card.status == StatusLevel.NORMAL, (card.label, card.value, card.status)


def test_pwr_nominal_transient_kpis_are_normal():
    """PWR snapshot KPIs stay green at full-power, nominal chemistry."""
    result = run_pwr({
        "power_fraction": 1.0,
        "control_rod_worth_pcm": 0.0,
        "boron_ppm": 1000.0,
        "coolant_flow_fraction": 1.0,
        "burnup_MWd_tU": 0.0,
        "time_since_scram_s": None,
    })
    power_frac = 1.0
    eta = 0.33
    mwe = power_frac * (float(cfg.P_RATED_TH) / 1e6) * eta
    rated = (float(cfg.P_RATED_TH) / 1e6) * eta
    q_lin = (cfg.P_RATED_TH / 1e3) / (cfg.N_FUEL_RODS * cfg.ACTIVE_FUEL_HEIGHT_M)
    t_clad = clad_outer_surface_temp(q_lin, result["core_outlet_temp_C"]).value
    margin = float(cfg.SAT_TEMP_PRIMARY_C) - t_clad

    cards = [
        make_keff_card(1.0),
        make_reactivity_card(0.0),
        KPICard(
            "Electrical power", mwe, "MWe",
            limit=rated * 0.50,
            warning_threshold=rated * 0.85,
            direction="higher_is_safer",
            description="test",
            display_max=electric_power_display_max_mwe(cfg.P_RATED_TH),
        ),
        KPICard(
            "Clad margin", margin, "°C to T_sat",
            limit=-5.0,
            warning_threshold=0.0,
            direction="higher_is_safer",
            description="test",
        ),
    ]
    for card in cards:
        assert card.status == StatusLevel.NORMAL, (card.label, card.value, card.status)


def test_unsafe_conditions_trip_or_warn():
    """Dangerous values must leave NORMAL — supercritical k, low DNBR, large ρ."""
    assert make_keff_card(1.01).status == StatusLevel.TRIP
    assert make_reactivity_card(600.0).status == StatusLevel.TRIP
    assert make_dnbr_card(0.95).status == StatusLevel.TRIP
    assert make_dnbr_card(1.20).status in (StatusLevel.WARNING, StatusLevel.LIMIT)
    assert make_dnbr_card(1.66).status == StatusLevel.NORMAL


def test_electric_kpi_bar_fill_tracks_eta():
    """Margin bar fill moves when η changes (fixed axis, not η-scaled display_max)."""
    p_th_mwe = float(cfg.P_RATED_TH) / 1e6
    axis = electric_power_display_max_mwe(cfg.P_RATED_TH)
    low = KPICard(
        "Electrical power", p_th_mwe * 0.25, "MWe",
        limit=p_th_mwe * 0.25 * 0.50,
        warning_threshold=p_th_mwe * 0.25 * 0.85,
        direction="higher_is_safer",
        description="test",
        display_max=axis,
    )
    high = KPICard(
        "Electrical power", p_th_mwe * 0.50, "MWe",
        limit=p_th_mwe * 0.50 * 0.50,
        warning_threshold=p_th_mwe * 0.50 * 0.85,
        direction="higher_is_safer",
        description="test",
        display_max=axis,
    )
    assert high.fill_pct > low.fill_pct


def test_steady_state_margin_bands():
    """|ρ| < 50 pcm is normal; large imbalance trips."""
    normal = KPICard(
        "Steady-state margin", 25.0, "pcm",
        limit=500.0, warning_threshold=50.0,
        direction="lower_is_safer", description="test", display_max=600.0,
    )
    warn = KPICard(
        "Steady-state margin", 120.0, "pcm",
        limit=500.0, warning_threshold=50.0,
        direction="lower_is_safer", description="test", display_max=600.0,
    )
    trip = KPICard(
        "Steady-state margin", 550.0, "pcm",
        limit=500.0, warning_threshold=50.0,
        direction="lower_is_safer", description="test", display_max=600.0,
    )
    assert normal.status == StatusLevel.NORMAL
    assert warn.status == StatusLevel.WARNING
    assert trip.status == StatusLevel.TRIP


def test_boron_letdown_stays_green_at_eoc():
    """Lifetime/operational letdown boron must not false-alarm near EOC."""
    for ppm in (45.0, 124.0, 13.0):
        card = make_boron_card(ppm, context="letdown")
        assert card.status == StatusLevel.NORMAL, (ppm, card.status)


def test_boron_margin_warns_low_ppm():
    """Transient margin view still warns when boron hold-down is low."""
    assert make_boron_card(50.0, context="margin").status == StatusLevel.WARNING
    assert make_boron_card(250.0, context="margin").status == StatusLevel.NORMAL


def test_informational_co2_year_zero():
    """Progress metrics must not trip at zero cumulative output."""
    card = make_informational_card("CO₂ avoided", 0.0, "Mt", "test", display_max=1.0)
    assert card.status == StatusLevel.NORMAL


def test_dnbr_na_shows_warning():
    """Unavailable DNBR must not appear healthy (green)."""
    from config import DNBR_LIMIT

    card = KPICard(
        "DNBR", 2.0, "—", float(DNBR_LIMIT), 1.50,
        direction="higher_is_safer",
        description="N/A",
        value_override="N/A",
        show_margin_bar=False,
        status_override=StatusLevel.WARNING,
    )
    assert card.status == StatusLevel.WARNING


def test_outage_days_zero_is_normal():
    """Days-to-outage = 0 during outage is informational, not a trip."""
    card = KPICard(
        "Days to outage", 0.0, "d",
        limit=0.0, warning_threshold=50.0,
        direction="higher_is_safer",
        description="In outage",
        status_override=StatusLevel.NORMAL,
    )
    assert card.status == StatusLevel.NORMAL


def test_transient_reactivity_subcritical_stays_normal():
    """Deep subcritical ρ after SCRAM must not false-warn via |ρ|."""
    for rho in (-300.0, -100.0, 0.0, 25.0):
        card = make_transient_reactivity_card(rho)
        assert card.status == StatusLevel.NORMAL, (rho, card.status)


def test_boron_monotone_at_commanded_power() -> None:
    """Lowering boron must increase net ρ at the commanded power setpoint."""
    from config import RHO_EXCESS_BOC_PCM
    from ui import transient as tr

    rho_excess_dk_k = RHO_EXCESS_BOC_PCM / 1e5
    prev = tr._net_rho_pcm_at_power(
        1.0, rod_worth_pcm=0.0, boron_ppm=1200.0, flow_frac=1.0,
        rod_frac=0.0, rho_excess_dk_k=rho_excess_dk_k,
    )
    for boron in (1100.0, 1000.0, 900.0):
        rho = tr._net_rho_pcm_at_power(
            1.0, rod_worth_pcm=0.0, boron_ppm=boron, flow_frac=1.0,
            rod_frac=0.0, rho_excess_dk_k=rho_excess_dk_k,
        )
        assert rho > prev
        prev = rho


def test_transient_reactivity_supercritical_warns_or_trips():
    """Positive supercritical excess must leave NORMAL."""
    assert make_transient_reactivity_card(250.0).status == StatusLevel.WARNING
    assert make_transient_reactivity_card(600.0).status == StatusLevel.TRIP
