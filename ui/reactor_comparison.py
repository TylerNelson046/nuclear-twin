# ui/reactor_comparison.py — Cross-reactor comparison at the default operating points.
#
# Every other page in this app shows ONE reactor in depth.  This page answers the question
# those pages cannot: put the four side by side, at the settings each one opens on, and show
# where they actually differ.  No physics here — every number is read back from the same
# model entry points the individual dashboards call (CLAUDE.md §9).
#
# Two rules make the comparison honest rather than merely tidy:
#
#   1. FIXED AT THE DEFAULTS.  This page ignores the live sliders.  It is a reference card
#      for the four default operating points (config.py's *_DEFAULT_* block), so the numbers
#      do not shift under the reader while they are being compared.
#
#   2. ONE ARITHMETIC FOR EVERYONE.  Lifetime energy is net MWe × capacity factor × design
#      life for all four — not each dashboard's own aged integral.  A comparison in which
#      each column is computed differently is not a comparison.  Where that departs from a
#      detail page, the note under the table says so.
#
# The scale spread is the reason most of these charts are logarithmic or normalised: the
# reactors run from an 8 MWth MSRE to a 3400 MWth PWR, and from a 650 °C salt to a 156
# million °C plasma.  A linear axis would render three of the four invisible.

from __future__ import annotations

import html
import math
from dataclasses import dataclass
from typing import Any

import plotly.graph_objects as go
import streamlit as st

import config as cfg
from ui.info_blurbs import blurb, render_chart_title
from ui.reactor_selector import (
    REACTOR_HELION,
    REACTOR_MSR,
    REACTOR_PWR,
    REACTOR_TOKAMAK,
)
from ui.theme import COLORS, apply_plotly_theme, inject_dark_theme, render_plotly_chart

# ─────────────────────────────────────────────────────────────────────────────
# Palette — four entities, one fixed hue each
# ─────────────────────────────────────────────────────────────────────────────
#
# Colour follows the REACTOR, never its rank or its position in a sorted bar, so the same
# machine keeps the same hue in every chart on the page.
#
# Cyan and orange are the app's own accents (ui/theme.COLORS).  The other two are chosen
# rather than borrowed: theme green (#3dd68c) against theme cyan measures ΔE 14.4 for normal
# vision — below the readable floor — so a four-series chart using both would be genuinely
# hard to read.  Violet and lime replace it here.  Validated as a categorical set against the
# panel surface #121820:
#
#   chroma floor      PASS  all 4 >= 0.1
#   CVD separation    PASS  worst pair orange↔lime  ΔE 9.0 deutan · 14.0 tritan
#   normal vision     PASS  worst pair orange↔lime  ΔE 17.1
#   contrast          PASS  all 4 >= 3:1
#
# (Lightness sits above the generic dark-mode band by design — this app's surface is
# near-black #0a0e14, where the house style runs brighter marks.)
REACTOR_COLORS: dict[str, str] = {
    REACTOR_PWR: "#4fd1ed",       # cyan   — theme accent; the reference reactor
    REACTOR_MSR: "#c3e35a",       # lime
    REACTOR_TOKAMAK: "#f3a033",   # orange — theme accent
    REACTOR_HELION: "#8b6df0",    # violet
}

# Display order: fission first, then fusion — the axis every chart reads along.
COMPARISON_ORDER: tuple[str, ...] = (
    REACTOR_PWR, REACTOR_MSR, REACTOR_TOKAMAK, REACTOR_HELION,
)

_HOURS_PER_YEAR: float = 24.0 * 365.25


# ─────────────────────────────────────────────────────────────────────────────
# One reactor's comparable numbers
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ReactorProfile:
    """
    One reactor at its default operating point, reduced to the quantities that mean the
    same thing across all four.

    Powers are [MW] / [MWe], temperatures [°C], efficiencies and capacity factors
    dimensionless, life [yr], lifetime energy [TWh].
    """

    key: str
    label: str              # full name for tables
    short: str              # axis-length name for charts
    family: str             # the physical mechanism
    fuel: str
    variant: str            # which concrete machine/cycle the defaults select

    P_primary_MW: float     # power the plant has to work with, before any conversion
    primary_basis: str      # what P_primary physically is — differs by reactor family
    P_gross_MWe: float      # electric power out of the conversion step
    P_recirc_MWe: float     # electric power the plant feeds straight back into itself
    P_net_MWe: float        # what is left for the grid  (gross − recirculating)

    eta_label: str
    capacity_factor: float | None    # None = the model does not project plant availability
    design_life_yr: float
    peak_temp_C: float
    peak_temp_where: str

    gain_metric: str        # k_eff (fission) or Q (fusion) — NOT the same quantity
    gain_value: float
    gain_note: str

    delivers_net_electricity: bool
    electricity_basis: str  # provenance: measured design, or hypothetical overlay

    @property
    def eta_conversion(self) -> float:
        """
        Primary power → gross electric [-], as ACHIEVED rather than as dialled in.

        Derived, not stored, so the cascade table chains exactly: a reader who multiplies
        row ① by row ② must land on row ③. It differs slightly from the reactor's own
        efficiency slider wherever the model applies a correction on top of it — the PWR's
        electrical output carries a core-outlet-temperature term (Eq I.2.5), so its 33 %
        slider delivers 32.9 % at the rated operating point.
        """
        if self.P_primary_MW <= 0.0:
            return 0.0
        return self.P_gross_MWe / self.P_primary_MW

    @property
    def lifetime_TWh(self) -> float:
        """Net electricity over the design life [TWh] — one arithmetic for all four."""
        cf = self.capacity_factor if self.capacity_factor is not None else 1.0
        return self.P_net_MWe * cf * _HOURS_PER_YEAR * self.design_life_yr / 1.0e6

    @property
    def net_fraction_of_primary(self) -> float:
        """Share of primary power that reaches the grid [-]; negative = a net consumer."""
        if self.P_primary_MW <= 0.0:
            return 0.0
        return self.P_net_MWe / self.P_primary_MW

    @property
    def recirc_fraction(self) -> float:
        """Share of GROSS electric the plant spends on itself [-]."""
        if self.P_gross_MWe <= 0.0:
            return 0.0
        return self.P_recirc_MWe / self.P_gross_MWe

    @property
    def color(self) -> str:
        return REACTOR_COLORS[self.key]


# ─────────────────────────────────────────────────────────────────────────────
# Profile builders — each calls the same model path its own dashboard uses
# ─────────────────────────────────────────────────────────────────────────────

def _pwr_profile() -> ReactorProfile:
    """PWR at the Transient defaults: rated power, rods out, critical boron. Eq I.1.1c."""
    from solvers.short_scale import find_critical_power_fraction, ode_steady_snapshot
    from ui.transient import (
        _electric_mwe,
        _k_eff_from_rho_pcm,
        _net_rho_pcm_at_power,
        _operating_power_fraction,
        _outlet_temp_from_power,
    )

    power_frac = cfg.PWR_DEFAULT_POWER_PCT / 100.0
    flow_frac = cfg.PWR_DEFAULT_COOLANT_FLOW_PCT / 100.0
    rod_frac = cfg.PWR_DEFAULT_ROD_INSERTION_PCT / 100.0
    snap = ode_steady_snapshot(
        power_frac,
        B_ppm=float(cfg.PWR_DEFAULT_BORON_PPM),
        mdot_kg_s=flow_frac * float(cfg.MDOT_RATED),
        rod_fraction=rod_frac,
        force_critical=False,
    )
    # Phase 5.5 — same operating-power path as Transient (criticality-limited)
    crit_pf, _ = find_critical_power_fraction(
        B_ppm=float(cfg.PWR_DEFAULT_BORON_PPM),
        flow_frac=flow_frac,
        rod_fraction=rod_frac,
    )
    operating_pf, _ = _operating_power_fraction(power_frac, crit_pf)
    T_outlet = _outlet_temp_from_power(operating_pf * float(cfg.P_RATED_TH), flow_frac)
    P_net = _electric_mwe(operating_pf, flow_frac, T_outlet, cfg.PWR_DEFAULT_ETA_THERMAL)

    # Design CF from the outage schedule (Eq I.5) — no 60-year baseline after Phase 3.
    capacity_factor = float(cfg.CYCLE_DAYS) / float(cfg.CYCLE_TOTAL_DAYS)

    rho_pcm = _net_rho_pcm_at_power(
        power_frac,
        boron_ppm=float(cfg.PWR_DEFAULT_BORON_PPM),
        flow_frac=flow_frac,
        rod_frac=rod_frac,
    )
    return ReactorProfile(
        key=REACTOR_PWR,
        label="Pressurized Water Reactor",
        short="PWR",
        family="Fission · thermal neutrons, water-cooled",
        fuel="Enriched UO₂ (≈4 % U-235), solid pellets",
        variant="Generic 4-loop PWR, beginning of life",
        P_primary_MW=float(cfg.P_RATED_TH) / 1e6,
        primary_basis="fission heat in the core",
        P_gross_MWe=P_net,
        P_recirc_MWe=0.0,
        P_net_MWe=P_net,
        eta_label="Rankine steam cycle",
        capacity_factor=capacity_factor,
        design_life_yr=float(cfg.PWR_LIFETIME_YEARS),
        peak_temp_C=float(snap.T_fuel_C),
        peak_temp_where="average fuel pellet",
        gain_metric="k_eff",
        gain_value=_k_eff_from_rho_pcm(rho_pcm),
        gain_note="chain reaction sustains itself; boron trims it to exactly 1",
        delivers_net_electricity=True,
        electricity_basis="Design basis — this is what a PWR is built to do.",
    )


def _msr_profile() -> ReactorProfile:
    """MSR at the Transient defaults: rated power, design flow, no rod step. [M-15]"""
    from physics.msr import efficiency as msr_eff
    from solvers.msr_long import run_msr_long
    from ui.msr_dashboard import _run_msr_transient

    power_frac = cfg.MSR_DEFAULT_POWER_PCT / 100.0
    P_th_MW = float(cfg.P_RATED_MSR_TH) / 1e6 * power_frac
    P_net = msr_eff.net_electric_power(
        cfg.P_RATED_MSR_TH * power_frac, cfg.MSR_DEFAULT_ETA_THERMAL,
    ) / 1e6

    run = _run_msr_transient(
        power_frac=power_frac,
        flow_frac=cfg.MSR_DEFAULT_FLOW_PCT / 100.0,
        control_pcm=float(cfg.MSR_DEFAULT_CONTROL_PCM),
        fuel_cycle=cfg.MSR_FUEL_CYCLE_ENRICHED_U,
        eps_strip=1.0 if cfg.MSR_DEFAULT_OFFGAS_ON else 0.0,
    )
    life = run_msr_long(
        years=float(cfg.MSR_LIFETIME_YEARS),
        n=power_frac,
        fuel_cycle_name=cfg.MSR_FUEL_CYCLE_ENRICHED_U,
    )
    return ReactorProfile(
        key=REACTOR_MSR,
        label="Molten Salt Reactor",
        short="MSR",
        family="Fission · thermal neutrons, liquid fuel",
        fuel="UF₄ dissolved in LiF-BeF₂-ZrF₄ salt",
        variant="MSRE-scale, enriched-uranium cycle",
        P_primary_MW=P_th_MW,
        primary_basis="fission heat in the circulating salt",
        P_gross_MWe=P_net,
        P_recirc_MWe=0.0,
        P_net_MWe=P_net,
        eta_label="high-temperature cycle (hypothetical)",
        capacity_factor=float(life["capacity_factor"].mean()),
        design_life_yr=float(cfg.MSR_LIFETIME_YEARS),
        peak_temp_C=float(run.T_fuel[-1]),
        peak_temp_where="fuel salt at the core outlet",
        gain_metric="k_eff",
        gain_value=1.0,
        gain_note="critical and self-regulating; rods parked at the default",
        delivers_net_electricity=True,
        electricity_basis=(
            "Hypothetical — the MSRE had no turbine. The efficiency is your assumption "
            "[M-15], applied to a real measured thermal power."
        ),
    )


def _tokamak_profile() -> ReactorProfile:
    """Tokamak at the default machine and reference discharge. [T-12], [T-16]"""
    from physics.tokamak import plant
    from physics.tokamak.machines import get_machine
    from solvers.tokamak_short import TokamakDrivers, solve_operating_point
    from solvers.tokamak_long import run_tokamak_long

    machine = get_machine(cfg.TOK_MACHINE_DEFAULT)
    drivers = TokamakDrivers(
        machine=machine,
        f_G=machine.fG_ref,
        Z_eff=machine.Zeff_ref,
        P_aux_MW=machine.P_aux_ref,
        H98=cfg.TOK_DEFAULT_H98,
    )
    op = solve_operating_point(drivers)
    out = plant.plant_output(
        op.P_fus, op.P_aux, op.P_brem, eta_electric=cfg.TOK_DEFAULT_ETA_ELECTRIC,
    )
    life = run_tokamak_long(
        cfg.TOK_MACHINE_DEFAULT,
        drivers=drivers,
        years=float(cfg.TOK_LIFETIME_YEARS),
        TBR=cfg.TOK_DEFAULT_TBR,
        eta_electric=cfg.TOK_DEFAULT_ETA_ELECTRIC,
    )
    return ReactorProfile(
        key=REACTOR_TOKAMAK,
        label="Tokamak (magnetic-confinement fusion)",
        short="Tokamak",
        family="Fusion · D-T, magnetically confined, steady flat-top",
        fuel="Deuterium + tritium (tritium bred in the blanket)",
        variant=f"{machine.label} at its reference discharge",
        P_primary_MW=out.P_thermal / 1e6,
        primary_basis="fusion + injected heating recovered as heat",
        P_gross_MWe=out.P_electric / 1e6,
        P_recirc_MWe=out.P_recirc / 1e6,
        P_net_MWe=(out.P_electric - out.P_recirc) / 1e6,
        eta_label="thermal cycle (hypothetical)",
        capacity_factor=float(life["cf"]),
        design_life_yr=float(cfg.TOK_LIFETIME_YEARS),
        peak_temp_C=float(op.T_keV) * cfg.KEV_TO_KELVIN - 273.15,
        peak_temp_where="volume-averaged plasma",
        gain_metric="Q",
        gain_value=float(op.Q),
        gain_note="fusion power ÷ heating power; the plasma is not yet self-heating",
        delivers_net_electricity=True,
        electricity_basis=(
            "Hypothetical — ITER is an experiment with no turbine hall. The fusion power "
            "is modelled; the power cycle on top of it is an assumption [T-16]."
        ),
    )


def _helion_profile() -> ReactorProfile:
    """Helion FRC at the faithful Polaris snapshot — the 0D result, not a claim. [H-15]"""
    from sim_runner import nominal_single_pulse_params
    from ui.helion_sections import compute_polaris_snapshot

    snap = compute_polaris_snapshot(nominal_single_pulse_params(), eta_circuit=0.0)
    gain, diag = snap.gain, snap.diag

    # A pulsed machine averaged over its repetition rate: every pulse costs one capacitor
    # discharge and returns Q_eng_gross of it.  [H-15]
    f_rep = float(cfg.HELION_F_REP_NOMINAL)
    P_in_MW = gain.E_cap * f_rep / 1e6
    P_out_MW = P_in_MW * float(gain.Q_eng_gross)
    return ReactorProfile(
        key=REACTOR_HELION,
        label="Helion-class FRC",
        short="Helion FRC",
        family="Fusion · D-³He, pulsed compression, direct conversion",
        fuel="Deuterium + helium-3 (³He bred from D-D)",
        variant="Polaris-class, faithful 0D single pulse",
        P_primary_MW=P_in_MW,
        primary_basis="capacitor bank discharged into the plasma, per pulse",
        P_gross_MWe=P_out_MW,
        P_recirc_MWe=P_in_MW,
        P_net_MWe=P_out_MW - P_in_MW,
        eta_label="pulse energy recovered (direct conversion)",
        capacity_factor=None,
        design_life_yr=float(cfg.HELION_LIFETIME_YEARS),
        peak_temp_C=float(diag.T_i_keV) * cfg.KEV_TO_KELVIN - 273.15,
        peak_temp_where="peak ion temperature at burn",
        gain_metric="Q_sci",
        gain_value=float(diag.Q_sci),
        gain_note="fusion energy ÷ energy into the plasma — about 30 000× short of 1",
        delivers_net_electricity=False,
        electricity_basis=(
            "The 0D model returns no net electricity at any setting: fusion power is far "
            "too small to repay the pulse. Direct-conversion efficiency is proprietary and "
            "not modelled — see the Helion page."
        ),
    )


@st.cache_data(show_spinner=False)
def build_comparison() -> tuple[ReactorProfile, ...]:
    """All four reactors at their default operating points, in display order."""
    builders = {
        REACTOR_PWR: _pwr_profile,
        REACTOR_MSR: _msr_profile,
        REACTOR_TOKAMAK: _tokamak_profile,
        REACTOR_HELION: _helion_profile,
    }
    return tuple(builders[key]() for key in COMPARISON_ORDER)


# ─────────────────────────────────────────────────────────────────────────────
# Formatting helpers
# ─────────────────────────────────────────────────────────────────────────────

def _fmt_power(mw: float) -> str:
    """Power [MW] across six orders of magnitude, always with a readable number of digits."""
    a = abs(mw)
    if a >= 100.0:
        return f"{mw:,.0f} MW"
    if a >= 10.0:
        return f"{mw:.1f} MW"
    if a >= 1.0:
        return f"{mw:.2f} MW"
    if a >= 0.001:
        return f"{mw * 1000.0:.1f} kW"
    return f"{mw * 1.0e6:.1f} W"


def _fmt_temp(temp_c: float) -> str:
    """Temperature [°C] from a 650 °C salt to a 156 000 000 °C plasma."""
    if temp_c >= 1.0e6:
        return f"{temp_c / 1.0e6:,.0f} million °C"
    return f"{temp_c:,.0f} °C"


def _fmt_pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.1f} %"


def _fmt_energy(twh: float, *, delivers: bool) -> str:
    """Lifetime energy [TWh]. Kept to one decimal below 100 so the table and the generated
    note underneath it quote the same figure — 14.88 must not print as 15 in one place and
    14.9 in the other."""
    if not delivers:
        return "none"
    if twh >= 100.0:
        return f"{twh:,.0f} TWh"
    if twh >= 1.0:
        return f"{twh:,.1f} TWh"
    return f"{twh:,.2f} TWh"


def _fmt_gain(p: ReactorProfile) -> str:
    if p.gain_value >= 0.01:
        return f"{p.gain_metric} = {p.gain_value:.3g}"
    return f"{p.gain_metric} = {p.gain_value:.1e}"


# ─────────────────────────────────────────────────────────────────────────────
# Tables
# ─────────────────────────────────────────────────────────────────────────────

_TABLE_CSS = """
<style>
.cmp-scroll { overflow-x: auto; margin-bottom: 0.25rem; }
.cmp-table {
    border-collapse: collapse;
    width: 100%;
    min-width: 720px;
    font-size: 0.82rem;
    color: #e8eef4;
}
.cmp-table th, .cmp-table td {
    border-bottom: 1px solid #1e2a38;
    padding: 0.42rem 0.6rem;
    text-align: right;
    vertical-align: top;
}
.cmp-table th:first-child, .cmp-table td:first-child {
    text-align: left;
    color: #7a8fa6;
    font-weight: 600;
    white-space: nowrap;
}
.cmp-table thead th {
    font-family: 'Rajdhani', sans-serif;
    font-size: 0.9rem;
    letter-spacing: 0.04em;
    border-bottom: 2px solid #1e2a38;
    text-align: right;
}
/* Identity is carried by a colour chip PLUS the name — never colour alone. */
.cmp-chip {
    display: inline-block;
    width: 0.6rem; height: 0.6rem;
    border-radius: 2px;
    margin-right: 0.4rem;
    vertical-align: baseline;
}
.cmp-row-head { color: #7a8fa6; }
.cmp-note { color: #7a8fa6; font-size: 0.78rem; line-height: 1.5; margin: 0.1rem 0 1.1rem; }
.cmp-neg { color: #e05260; }
.cmp-sub { color: #7a8fa6; font-size: 0.72rem; display: block; }
</style>
"""


def _header_cells(profiles: tuple[ReactorProfile, ...]) -> str:
    return "".join(
        f'<th><span class="cmp-chip" style="background:{p.color}"></span>{html.escape(p.short)}'
        f'<span class="cmp-sub">{html.escape(p.variant)}</span></th>'
        for p in profiles
    )


def _row(label: str, cells: list[str]) -> str:
    body = "".join(f"<td>{c}</td>" for c in cells)
    return f"<tr><td>{html.escape(label)}</td>{body}</tr>"


def design_point_rows(profiles: tuple[ReactorProfile, ...]) -> list[tuple[str, list[str]]]:
    """The headline table's rows — (label, one cell per reactor), pure so tests can read it."""
    return [
        ("How it releases energy", [html.escape(p.family) for p in profiles]),
        ("Fuel", [html.escape(p.fuel) for p in profiles]),
        ("Primary power", [
            f"{_fmt_power(p.P_primary_MW)}<span class='cmp-sub'>{html.escape(p.primary_basis)}</span>"
            for p in profiles
        ]),
        ("Gross electric power", [_fmt_power(p.P_gross_MWe) for p in profiles]),
        ("House load (recirc.)", [
            _fmt_power(p.P_recirc_MWe) if p.P_recirc_MWe > 0.0
            else "<span class='cmp-sub'>none modelled</span>"
            for p in profiles
        ]),
        ("Net electric power", [
            (f"<span class='cmp-neg'>{_fmt_power(p.P_net_MWe)}</span>"
             if p.P_net_MWe < 0 else _fmt_power(p.P_net_MWe))
            for p in profiles
        ]),
        ("Conversion efficiency", [
            f"{_fmt_pct(p.eta_conversion)}<span class='cmp-sub'>{html.escape(p.eta_label)}</span>"
            for p in profiles
        ]),
        ("Capacity factor", [_fmt_pct(p.capacity_factor) for p in profiles]),
        ("Design life", [f"{p.design_life_yr:.0f} yr" for p in profiles]),
        ("Electricity over that life", [
            _fmt_energy(p.lifetime_TWh, delivers=p.delivers_net_electricity) for p in profiles
        ]),
        ("Hottest place in the plant", [
            f"{_fmt_temp(p.peak_temp_C)}<span class='cmp-sub'>{html.escape(p.peak_temp_where)}</span>"
            for p in profiles
        ]),
        ("Energy gain", [
            f"{_fmt_gain(p)}<span class='cmp-sub'>{html.escape(p.gain_note)}</span>"
            for p in profiles
        ]),
    ]


def cascade_rows(profiles: tuple[ReactorProfile, ...]) -> list[tuple[str, list[str]]]:
    """
    The chain that turns primary power into delivered electricity.

    Each row is derived from the one above it — this is the correlation the summary table
    only hints at. Reading down a column tells you exactly where that reactor loses.
    """
    return [
        ("① Primary power", [_fmt_power(p.P_primary_MW) for p in profiles]),
        ("② × conversion efficiency", [_fmt_pct(p.eta_conversion) for p in profiles]),
        ("③ = gross electric", [_fmt_power(p.P_gross_MWe) for p in profiles]),
        ("④ − power to run the plant", [
            "in ② already" if p.P_recirc_MWe == 0.0 else _fmt_power(p.P_recirc_MWe)
            for p in profiles
        ]),
        ("⑤ = net to the grid", [
            (f"<span class='cmp-neg'>{_fmt_power(p.P_net_MWe)}</span>"
             if p.P_net_MWe < 0 else _fmt_power(p.P_net_MWe))
            for p in profiles
        ]),
        ("Share of primary power delivered", [
            (f"<span class='cmp-neg'>{p.net_fraction_of_primary * 100:.1f} %</span>"
             if p.net_fraction_of_primary < 0 else f"{p.net_fraction_of_primary * 100:.1f} %")
            for p in profiles
        ]),
        ("⑥ × capacity factor", [_fmt_pct(p.capacity_factor) for p in profiles]),
        ("⑦ × design life = electricity", [
            _fmt_energy(p.lifetime_TWh, delivers=p.delivers_net_electricity) for p in profiles
        ]),
    ]


def _by_key(profiles: tuple[ReactorProfile, ...], key: str) -> ReactorProfile:
    return next(p for p in profiles if p.key == key)


def lifetime_energy_note(profiles: tuple[ReactorProfile, ...]) -> str:
    """
    Explain this page's lifetime-energy arithmetic, in the page's own live numbers.

    Generated rather than written down: a hardcoded "562 TWh" in a blurb goes stale the
    moment a default moves, and this repo has been bitten by exactly that.
    """
    pwr = _by_key(profiles, REACTOR_PWR)
    tok = _by_key(profiles, REACTOR_TOKAMAK)
    return (
        f"Electricity over the design life is net MWe × capacity factor × design life — the "
        f"same arithmetic in every column, which is what makes the columns comparable. Two "
        f"consequences worth knowing before you quote these figures. "
        f"<strong>Aging is not in them:</strong> the PWR Lifetime page integrates 60 years of "
        f"steam-generator decay and lands below the {pwr.lifetime_TWh:,.0f} TWh here. "
        f"<strong>These are net, not gross:</strong> the Tokamak Lifetime page reports gross "
        f"generation, so its figure is far above the {tok.lifetime_TWh:,.1f} TWh here — the "
        f"difference is the {tok.P_recirc_MWe:,.0f} MW the machine spends on its own heating, "
        f"which this page charges against it."
    )


def recirculating_note(profiles: tuple[ReactorProfile, ...]) -> str:
    """The row-④ finding, in live numbers: what each machine spends to run itself."""
    tok = _by_key(profiles, REACTOR_TOKAMAK)
    hel = _by_key(profiles, REACTOR_HELION)
    return (
        f"The tokamak generates {_fmt_power(tok.P_gross_MWe)} and spends "
        f"{_fmt_power(tok.P_recirc_MWe)} of it — {tok.recirc_fraction * 100:.0f}% — keeping "
        f"its own plasma hot, which is why a machine with a respectable "
        f"{tok.gain_metric} = {tok.gain_value:.1f} still delivers only "
        f"{tok.net_fraction_of_primary * 100:.0f}% of the heat it captures. The Helion pulse "
        f"is starker: {_fmt_power(hel.P_gross_MWe)} comes back out of the "
        f"{_fmt_power(hel.P_primary_MW)} that fired it, so there is nothing to deliver and "
        f"the net figure is negative."
    )


def _render_table(profiles: tuple[ReactorProfile, ...],
                  rows: list[tuple[str, list[str]]]) -> None:
    body = "".join(_row(label, cells) for label, cells in rows)
    st.markdown(
        '<div class="cmp-scroll"><table class="cmp-table">'
        f"<thead><tr><th></th>{_header_cells(profiles)}</tr></thead>"
        f"<tbody>{body}</tbody></table></div>",
        unsafe_allow_html=True,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Charts
# ─────────────────────────────────────────────────────────────────────────────

def delivered_fraction_figure(profiles: tuple[ReactorProfile, ...]) -> go.Figure:
    """
    Share of primary power that reaches the grid — the one chart that ranks all four.

    A polarity story, so it is drawn about zero: three reactors deliver, one consumes.
    Because the quantity is a fraction it needs no log axis and no normalisation trick —
    a 3400 MW PWR and a 5 MW pulsed machine are directly comparable here.
    """
    ordered = sorted(profiles, key=lambda p: p.net_fraction_of_primary)
    fig = go.Figure()
    for p in ordered:
        value = p.net_fraction_of_primary * 100.0
        fig.add_trace(go.Bar(
            y=[p.short], x=[value],
            name=p.short,
            orientation="h",
            marker_color=p.color,
            text=[f"{value:+.1f}%"],
            textposition="outside",
            hovertemplate=(
                f"<b>{p.short}</b><br>{_fmt_power(p.P_net_MWe)} to the grid<br>"
                f"from {_fmt_power(p.P_primary_MW)} of {p.primary_basis}"
                "<extra></extra>"
            ),
        ))
    fig.add_vline(x=0.0, line=dict(color=COLORS["muted"], width=1.5))
    fig.update_layout(
        xaxis_title="Share of primary power delivered to the grid [%]",
        yaxis_title="",
        # Headroom past the extremes so the outside value labels are not clipped.
        xaxis=dict(range=[-128, 72]),
        barmode="group",
        showlegend=False,
        bargap=0.45,
    )
    return apply_plotly_theme(fig, height=300)


def plant_scale_figure(profiles: tuple[ReactorProfile, ...]) -> go.Figure:
    """
    Primary power vs gross electric, log axis.

    Log because the four span 8 MW to 3400 MW; on a linear axis the MSRE bar is one pixel.
    Gross rather than net electric so every value stays positive and the axis stays log —
    the net number, including its sign, is the chart above and the tables.
    """
    fig = go.Figure()
    for series, values, pattern in (
        ("Primary power (solid)", [p.P_primary_MW for p in profiles], ""),
        ("Gross electric (hatched)", [p.P_gross_MWe for p in profiles], "/"),
    ):
        fig.add_trace(go.Bar(
            x=[p.short for p in profiles],
            y=values,
            name=series,
            marker=dict(
                color=[p.color for p in profiles],
                # Texture, not a second hue: the two series must stay distinguishable
                # without spending another colour that would collide with a reactor's.
                pattern_shape=pattern,
                pattern_fgcolor=COLORS["bg"],
                pattern_size=4,
            ),
            text=[_fmt_power(v) for v in values],
            textposition="outside",
            hovertemplate="<b>%{x}</b><br>" + series + ": %{text}<extra></extra>",
        ))
    fig.update_layout(
        yaxis_title="Power [MW] — log scale",
        # Floor below Helion's 0.16 MW so its bar has visible height rather than sitting
        # flat on the axis; ceiling above the PWR's 3400 MW so its label clears the top.
        yaxis=dict(type="log", range=[-1.5, 4.4]),
        barmode="group",
        legend=dict(orientation="h", y=1.12, x=0),
    )
    return apply_plotly_theme(fig, height=340)


def efficiency_availability_figure(profiles: tuple[ReactorProfile, ...]) -> go.Figure:
    """
    The two intensive KPIs, side by side: how well it converts, and how often it runs.

    Both are fractions of 1, so this is the one comparison with no scale problem at all.
    Helion has no capacity-factor bar — the Helion model is a single-pulse analysis and
    projects no plant availability; an invented number would be the wrong kind of tidy.
    """
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=[p.short for p in profiles],
        y=[p.eta_conversion * 100.0 for p in profiles],
        name="Conversion efficiency (solid)",
        marker=dict(color=[p.color for p in profiles]),
        text=[f"{p.eta_conversion * 100:.0f}%" for p in profiles],
        textposition="outside",
        hovertemplate="<b>%{x}</b><br>converts %{y:.1f}% of primary power<extra></extra>",
    ))
    fig.add_trace(go.Bar(
        x=[p.short for p in profiles],
        # None, not 0: a zero-height bar would read as "runs 0 % of the time" rather than
        # "this model does not project availability". The gap is annotated instead.
        y=[None if p.capacity_factor is None else p.capacity_factor * 100.0
           for p in profiles],
        name="Capacity factor (hatched)",
        marker=dict(
            color=[p.color for p in profiles],
            pattern_shape="/",
            pattern_fgcolor=COLORS["bg"],
            pattern_size=4,
        ),
        # One decimal: a 99.6 % capacity factor must not round up to a flat 100 %.
        text=["" if p.capacity_factor is None else f"{p.capacity_factor * 100:.1f}%"
              for p in profiles],
        textposition="outside",
        hovertemplate="<b>%{x}</b><br>running %{y:.1f}% of the time<extra></extra>",
    ))
    for p in profiles:
        if p.capacity_factor is None:
            fig.add_annotation(
                x=p.short, y=6.0, text="availability<br>not modelled",
                showarrow=False, xshift=22, xanchor="left", align="left",
                font=dict(color=COLORS["muted"], size=9),
            )
    fig.update_layout(
        yaxis_title="Percent",
        yaxis=dict(range=[0, 112]),
        barmode="group",
        legend=dict(orientation="h", y=1.12, x=0),
    )
    fig = apply_plotly_theme(fig, height=340)
    # Room on the right for the "not modelled" note that stands in for a missing bar.
    fig.update_layout(margin_r=76)
    return fig


def operating_temperature_figure(profiles: tuple[ReactorProfile, ...]) -> go.Figure:
    """
    The hottest place in each plant, log scale — the physical gulf between fission and fusion.

    Five orders of magnitude separate a molten-salt loop from a burning plasma, which is why
    one reactor family is a plumbing problem and the other is a confinement problem.
    """
    ordered = sorted(profiles, key=lambda p: p.peak_temp_C)
    fig = go.Figure()
    for p in ordered:
        fig.add_trace(go.Bar(
            y=[p.short], x=[p.peak_temp_C],
            name=p.short,
            orientation="h",
            marker_color=p.color,
            text=[_fmt_temp(p.peak_temp_C)],
            textposition="outside",
            hovertemplate=f"<b>{p.short}</b><br>{p.peak_temp_where}<extra></extra>",
        ))
    # Solar photosphere: 5772 K effective temperature, in °C to match the axis. A reference
    # the reader already has an intuition for — both plasmas run far past it.
    sun_C = 5772.0 - 273.15
    fig.add_vline(x=sun_C, line=dict(color=COLORS["muted"], width=1, dash="dot"))
    # Placed by hand rather than via add_vline's annotation: that one anchors outside the
    # plotting area, where the figure's top margin clips it. On a log axis an annotation's
    # x is in log10 units.
    fig.add_annotation(
        x=math.log10(sun_C), y=0.02, xref="x", yref="paper",
        text="surface of the Sun", showarrow=False,
        xanchor="left", yanchor="bottom", xshift=4,
        font=dict(color=COLORS["muted"], size=10),
    )
    fig.update_layout(
        xaxis_title="Peak operating temperature [°C] — log scale",
        yaxis_title="",
        xaxis=dict(type="log", range=[2.4, 9.4]),
        showlegend=False,
        bargap=0.45,
    )
    return apply_plotly_theme(fig, height=300)


# ─────────────────────────────────────────────────────────────────────────────
# Page
# ─────────────────────────────────────────────────────────────────────────────

def render_reactor_comparison() -> None:
    """Cross-reactor comparison page: two tables, four charts, all at the defaults."""
    inject_dark_theme()
    st.markdown(_TABLE_CSS, unsafe_allow_html=True)

    with st.spinner("Running all four reactors at their default operating points…"):
        profiles = build_comparison()

    st.caption(blurb("cmp_intro"))

    render_chart_title("The four plants at their default settings", "cmp_design_table")
    _render_table(profiles, design_point_rows(profiles))
    st.markdown(
        f'<p class="cmp-note">{blurb("cmp_design_table_note")}</p>'
        f'<p class="cmp-note">{lifetime_energy_note(profiles)}</p>',
        unsafe_allow_html=True,
    )

    render_chart_title("From primary power to the grid", "cmp_cascade_table")
    _render_table(profiles, cascade_rows(profiles))
    st.markdown(
        f'<p class="cmp-note">{blurb("cmp_cascade_table_note")} '
        f"{recirculating_note(profiles)}</p>",
        unsafe_allow_html=True,
    )

    render_chart_title("Where the four actually differ", "cmp_charts")
    left, right = st.columns(2)
    with left:
        render_chart_title("Does it deliver electricity?", "cmp_delivered_chart")
        render_plotly_chart(delivered_fraction_figure(profiles), use_container_width=True)
    with right:
        render_chart_title("How big is the plant?", "cmp_scale_chart")
        render_plotly_chart(plant_scale_figure(profiles), use_container_width=True)

    left2, right2 = st.columns(2)
    with left2:
        render_chart_title("Efficiency and uptime", "cmp_efficiency_chart")
        render_plotly_chart(efficiency_availability_figure(profiles), use_container_width=True)
    with right2:
        render_chart_title("How hot does it run?", "cmp_temperature_chart")
        render_plotly_chart(operating_temperature_figure(profiles), use_container_width=True)

    render_chart_title("What each number is worth", "cmp_provenance")
    for p in profiles:
        st.markdown(
            f'<p class="cmp-note"><span class="cmp-chip" style="background:{p.color}"></span>'
            f"<strong>{html.escape(p.short)}</strong> — {html.escape(p.electricity_basis)}</p>",
            unsafe_allow_html=True,
        )
